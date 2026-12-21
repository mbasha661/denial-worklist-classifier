"""Check the action worklist against the denial export it came from.

This is not a second classifier: it does not decide anything. It reconciles the workbook:
every claim is accounted for once, every action row is complete, the summary adds up, and
every row the rules could not classify is on the exceptions sheet.

python scripts/verify_output.py
python scripts/verify_output.py --export data/input/denial_export.xlsx --worklist data/output/denial_action_worklist.xlsx
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

VALID_ACTIONS = {"Resubmit", "Appeal", "Patient responsibility", "Human review"}
VALID_PRIORITIES = {"P1", "P2", "P3", "P4"}
REQUIRED_FIELDS = ["Action", "Reason", "Priority", "Deadline Date", "Assigned Bucket"]


def sheet_records(worksheet) -> list[dict]:
    rows = list(worksheet.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
    records = []
    for row in rows[1:]:
        if all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        records.append({headers[index]: row[index] for index in range(len(headers)) if index < len(row)})
    return records


def read_action_table(worksheet) -> tuple[dict[str, tuple[int, float]], float | None]:
    """Read the 'By action' table on the Summary sheet, wherever it sits on the page."""
    table: dict[str, tuple[int, float]] = {}
    total: float | None = None
    in_table = False
    for row in worksheet.iter_rows(values_only=True):
        cells = list(row) + [None] * (4 - len(row))
        first = str(cells[0]).strip() if cells[0] is not None else ""
        if not in_table:
            if first == "Action" and str(cells[1]).strip() == "Claims":
                in_table = True
            continue
        if first in VALID_ACTIONS:
            table[first] = (int(cells[1] or 0), round(float(cells[3] or 0), 2))
        elif first == "Total classified":
            total = round(float(cells[3] or 0), 2)
            break
        elif not first:
            break
    return table, total


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile the action worklist with the denial export.")
    parser.add_argument("--export", default="data/input/denial_export.xlsx")
    parser.add_argument("--worklist", default="data/output/denial_action_worklist.xlsx")
    args = parser.parse_args()

    export_path = Path(args.export)
    worklist_path = Path(args.worklist)
    for path in (export_path, worklist_path):
        if not path.exists():
            print(f"FAIL  file not found: {path}")
            return 1

    export_sheet = load_workbook(export_path, data_only=True).worksheets[0]
    export_rows = sheet_records(export_sheet)

    workbook = load_workbook(worklist_path, data_only=True)
    worklist = sheet_records(workbook["Action Worklist"])
    exceptions = sheet_records(workbook["Exceptions"])

    checks: list[tuple[bool, str]] = []

    # 1. Every export row is accounted for exactly once.
    export_claims = [str(row.get("Claim ID") or "").strip() for row in export_rows]
    with_claim_id = [claim for claim in export_claims if claim]
    worklist_claims = Counter(str(row.get("Claim ID") or "").strip() for row in worklist)
    exception_claims = Counter(str(row.get("Claim ID") or "").strip() for row in exceptions)

    missing = [claim for claim in with_claim_id if worklist_claims[claim] + exception_claims[claim] == 0]
    duplicated = [claim for claim, count in worklist_claims.items() if count > 1]
    checks.append((not missing, f"every claim in the export is on the worklist or the exceptions sheet ({len(missing)} missing)"))
    checks.append((not duplicated, f"no claim appears twice on the worklist ({len(duplicated)} duplicated)"))

    # 2. Every action row is complete and uses a known action and priority.
    incomplete = [
        row.get("Claim ID")
        for row in worklist
        if any(row.get(field) in (None, "") for field in REQUIRED_FIELDS)
        or row.get("Action") not in VALID_ACTIONS
        or row.get("Priority") not in VALID_PRIORITIES
    ]
    checks.append(
        (
            not incomplete,
            f"every action row has action, reason, priority, deadline and bucket ({len(incomplete)} incomplete)",
        )
    )

    # 3. Nothing the rules could not classify is left without a person looking at it.
    unclassified_on_exceptions = [row for row in exceptions if row.get("Exception") in ("unknown_carc", "missing_carc")]
    flagged = {str(row.get("Claim ID") or "").strip() for row in unclassified_on_exceptions}
    unreviewed = [
        row.get("Claim ID")
        for row in worklist
        if row.get("Action") == "Human review"
        and row.get("Rule Applied") == "unclassified.unknown_code"
        and str(row.get("Claim ID") or "").strip() not in flagged
    ]
    checks.append((not unreviewed, f"every unknown-code row is also on the exceptions sheet ({len(unreviewed)} missing)"))

    # 4. The summary adds up against the worklist rows.
    summary_by_action, summary_total = read_action_table(workbook["Summary"])

    worklist_by_action: dict[str, list[float]] = {}
    for row in worklist:
        worklist_by_action.setdefault(row.get("Action"), []).append(float(row.get("Open Balance") or 0))

    counts_match = True
    money_match = True
    detail = []
    for label in VALID_ACTIONS:
        expected_count = len(worklist_by_action.get(label, []))
        expected_money = round(sum(worklist_by_action.get(label, [])), 2)
        summary_count, summary_money = summary_by_action.get(label, (0, 0.0))
        if int(summary_count or 0) != expected_count:
            counts_match = False
            detail.append(f"{label}: summary {summary_count} vs rows {expected_count}")
        if round(float(summary_money or 0), 2) != expected_money:
            money_match = False
            detail.append(f"{label}: summary {summary_money} vs rows {expected_money}")

    checks.append(
        (
            counts_match,
            "summary claim counts equal the worklist rows" + (f" ({'; '.join(detail)})" if detail else ""),
        )
    )
    checks.append((money_match, "summary dollars equal the worklist open balances"))

    total_open = round(sum(float(row.get("Open Balance") or 0) for row in worklist), 2)
    checks.append(
        (
            summary_total == total_open,
            f"summary total {summary_total} equals the worklist total {total_open}",
        )
    )

    print(f"Export  : {export_path} ({len(export_rows)} rows)")
    print(f"Worklist: {worklist_path} ({len(worklist)} action rows, {len(exceptions)} exceptions)")
    print()
    failed = 0
    for ok, message in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {message}")
        failed += 0 if ok else 1
    print()
    print(f"{len(checks) - failed} of {len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
