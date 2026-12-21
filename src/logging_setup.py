"""Logging for the run: console, a readable text log and a JSON-lines log.

Every line carries the run ID, and every line that belongs to a claim carries the
claim ID, so one claim can be followed across the whole run.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path


class RunContextFilter(logging.Filter):
    """Stamp each record with the run ID and, when the caller set one, the claim ID."""

    def __init__(self, run_id: str) -> None:
        super().__init__()
        self.run_id = run_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = self.run_id
        if not hasattr(record, "claim_id"):
            record.claim_id = "-"
        return True


class JsonLinesFormatter(logging.Formatter):
    """One JSON object per line, for a log search tool or a dashboard."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "run_id": getattr(record, "run_id", "-"),
            "claim_id": getattr(record, "claim_id", "-"),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


TEXT_FORMAT = "%(asctime)s | %(levelname)-7s | %(run_id)s | [%(claim_id)s] %(message)s"


def setup_logging(
    log_dir: Path,
    run_id: str,
    level: str = "INFO",
    json_lines: bool = True,
) -> tuple[logging.Logger, Path, Path | None]:
    """Configure the root logger and return it with the log file paths."""
    log_dir.mkdir(parents=True, exist_ok=True)
    text_path = log_dir / f"{run_id}.log"
    json_path = log_dir / f"{run_id}.jsonl" if json_lines else None

    logger = logging.getLogger("denial_worklist")
    logger.setLevel(getattr(logging, level, logging.INFO))
    logger.handlers.clear()
    logger.propagate = False

    context = RunContextFilter(run_id)

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter(TEXT_FORMAT, datefmt="%H:%M:%S"))
    console.addFilter(context)

    text_file = logging.FileHandler(text_path, encoding="utf-8")
    text_file.setFormatter(logging.Formatter(TEXT_FORMAT, datefmt="%Y-%m-%d %H:%M:%S"))
    text_file.addFilter(context)

    logger.addHandler(console)
    logger.addHandler(text_file)

    if json_path is not None:
        json_file = logging.FileHandler(json_path, encoding="utf-8")
        json_file.setFormatter(JsonLinesFormatter())
        json_file.addFilter(context)
        logger.addHandler(json_file)

    return logger, text_path, json_path
