"""Run the denial worklist classifier.

python -m src.main                      # use config/config.ini
python -m src.main --limit 10           # first ten rows, for a demo
python -m src.main --rules config/rules.yaml --input data/input/denial_export.xlsx

Exit code 0: every row classified, no exceptions.
Exit code 1: the run finished but at least one row went to the exceptions sheet.
Exit code 2: the run could not start (bad config, missing file, unusable rules).
"""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from .config import ConfigError, load_config, load_rules
from .denial_export import ExportError, read_export
from .logging_setup import setup_logging
from .rules_engine import ACTIONS, ACTION_LABELS, RulesEngine, RulesError
from .worklist import ExceptionRow, build_summary, write_action_worklist


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Classify a payer denial export into an action worklist.")
    parser.add_argument("--config", default="config/config.ini", help="settings file (default: config/config.ini)")
    parser.add_argument("--rules", help="rule file, overrides the one in the config")
    parser.add_argument("--input", help="denial export workbook, overrides the one in the config")
    parser.add_argument("--output-dir", help="folder for the output workbook")
    parser.add_argument("--log-dir", help="folder for the log files")
    parser.add_argument("--limit", type=int, help="classify only the first N rows")
    return parser.parse_args(argv)


def _print_summary(summary: dict, output_path: Path, run_id: str, duration: float, exception_count: int) -> None:
    print()
    print(f"Run {run_id} finished in {duration:.2f}s")
    print(f"Output: {output_path}")
    print()
    print(f"{'Action':<24}{'Claims':>8}{'Billed':>14}{'Open balance':>16}")
    print("-" * 62)
    for action in ACTIONS:
        stats = summary["by_action"][action]
        print(
            f"{ACTION_LABELS[action]:<24}{int(stats['claims']):>8}"
            f"{stats['billed']:>14,.2f}{stats['open_balance']:>16,.2f}"
        )
    print("-" * 62)
    print(
        f"{'Total classified':<24}{summary['classified']:>8}"
        f"{summary['total_billed']:>14,.2f}{summary['total_open_balance']:>16,.2f}"
    )
    print()
    priorities = ", ".join(f"{name} {int(stats['claims'])}" for name, stats in summary["by_priority"].items())
    print(f"By priority: {priorities or 'none'}")
    print(f"Priority escalated by aging or value: {summary['escalated']}")
    print(f"Sent to exceptions: {exception_count}")
    print()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    started = time.perf_counter()

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    rules_file = Path(args.rules).resolve() if args.rules else config.rules_file
    input_file = Path(args.input).resolve() if args.input else config.input_workbook
    output_dir = Path(args.output_dir).resolve() if args.output_dir else config.output_dir
    log_dir = Path(args.log_dir).resolve() if args.log_dir else config.log_dir
    limit = args.limit if args.limit is not None else config.limit

    run_id = f"{config.run_id_prefix}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    logger, text_log, json_log = setup_logging(log_dir, run_id, config.log_level, config.json_lines)

    logger.info("Denial worklist classifier starting")
    logger.info(f"Run ID: {run_id}")
    logger.info(f"Input export: {input_file}")
    logger.info(f"Rules file: {rules_file}")
    logger.info(f"Output: {output_dir / config.output_workbook}")

    try:
        rules = load_rules(rules_file)
        engine = RulesEngine(rules)
    except (ConfigError, RulesError) as exc:
        logger.error(f"Rules cannot be used: {exc}")
        print(f"rules error: {exc}", file=sys.stderr)
        return 2

    logger.info(
        f"Rules loaded: version {rules.get('version', 'unversioned')}, "
        f"{len(engine.carc_rules)} CARC codes, {len(engine.payer_overrides)} payer override sets, "
        f"aging at {engine.aging['escalate_after_days']} days, "
        f"high value from {engine.amounts.get('high_value_threshold', 0):,.2f}"
    )

    try:
        export = read_export(input_file, config.input_sheet)
    except ExportError as exc:
        logger.error(f"Denial export cannot be read: {exc}")
        print(f"input error: {exc}", file=sys.stderr)
        return 2

    rows = export.rows[:limit] if limit and limit > 0 else export.rows
    logger.info(f"Rows in export: {len(export.rows)}, rows in this run: {len(rows)}")

    run_date = date.today()
    results = []
    exceptions: list[ExceptionRow] = []

    for row in rows:
        claim_ref = row.claim_id or "(no claim id)"

        if row.errors:
            detail = "; ".join(row.errors)
            exceptions.append(ExceptionRow(row=row, reason="data_error", detail=detail))
            logger.error(f"not classified, {detail}", extra={"claim_id": claim_ref})
            continue

        decision = engine.classify(row, run_date)
        results.append((row, decision))

        if decision.exception_flag:
            exceptions.append(
                ExceptionRow(
                    row=row,
                    reason=decision.exception_flag,
                    detail=f"No rule matched CARC '{row.carc or 'blank'}'. Routed to human review.",
                )
            )
            logger.warning(
                f"{decision.exception_flag}, routed to human review ({decision.action}, {decision.priority})",
                extra={"claim_id": claim_ref},
            )
        else:
            logger.info(
                f"{decision.action} | {decision.priority} | {decision.bucket} | "
                f"due {decision.deadline_date} | rule {decision.rule_applied}",
                extra={"claim_id": claim_ref},
            )

    duration = time.perf_counter() - started
    summary = build_summary(results, exceptions)
    output_path = output_dir / config.output_workbook

    try:
        write_action_worklist(
            output_path,
            headers=export.headers,
            results=results,
            exceptions=exceptions,
            run_info={
                "run_id": run_id,
                "input_file": str(input_file),
                "rules_file": str(rules_file),
                "rules_version": rules.get("version", ""),
                "rows_in_export": len(export.rows),
                "duration": f"{duration:.2f}s",
            },
        )
    except PermissionError:
        logger.error(f"Cannot write {output_path}: the file is open in Excel. Close it and run again.")
        print(f"output error: close {output_path} and run again", file=sys.stderr)
        return 2

    logger.info(
        f"Run summary: {summary['classified']} classified, {len(exceptions)} exceptions, "
        f"{summary['escalated']} escalated, "
        + ", ".join(f"{ACTION_LABELS[a]} {int(summary['by_action'][a]['claims'])}" for a in ACTIONS)
        + f", open balance {summary['total_open_balance']:,.2f}"
    )
    logger.info(f"Output written: {output_path}")
    logger.info(f"Log files: {text_log}" + (f", {json_log}" if json_log else ""))

    _print_summary(summary, output_path, run_id, duration, len(exceptions))
    return 1 if exceptions else 0


if __name__ == "__main__":
    raise SystemExit(main())
