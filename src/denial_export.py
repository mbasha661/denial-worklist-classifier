"""Read the payer denial export and turn each spreadsheet row into a DenialRow.

The export is the only input. Nothing is invented here: a blank or unreadable value
becomes a data error on the row, and the row is sent to the exceptions sheet instead of
being classified on a guess.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .rules_engine import DenialRow


class ExportError(Exception):
    """The denial export cannot be read at all (missing file, sheet or columns)."""


# Header text in the export -> the field it feeds. Matching is case- and space-insensitive.
COLUMN_MAP = {
    "claim id": "claim_id",
    "claim number": "claim_id",
    "payer": "payer",
    "payer name": "payer",
    "dos": "dos",
    "date of service": "dos",
    "billed": "billed",
    "billed amount": "billed",
    "allowed": "allowed",
    "allowed amount": "allowed",
    "paid": "paid",
    "paid amount": "paid",
    "carc": "carc",
    "carc code": "carc",
    "rarc": "rarc",
    "rarc code": "rarc",
    "remark": "remark",
    "remarks": "remark",
    "denial date": "denial_date",
    "days since denial": "days_since_denial",
}

REQUIRED_FIELDS = (
    "claim_id",
    "payer",
    "dos",
    "billed",
    "allowed",
    "paid",
    "carc",
    "rarc",
    "remark",
    "days_since_denial",
)

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d %b %Y", "%b %d, %Y")


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split()).strip()


def _header_key(text: Any) -> str:
    return _clean(text).lower().rstrip(":")


def parse_money(value: Any) -> float:
    """'$1,150.00' -> 1150.0, '(250.00)' -> -250.0, None -> 0.0."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    text = str(value).strip().replace("$", "").replace(",", "").replace(" ", "")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    number = float(text)
    return round(-number if negative else number, 2)


def parse_date(value: Any) -> dt.date | None:
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if not text:
        return None
    return int(float(text))


@dataclass
class Export:
    headers: list[str]
    rows: list[DenialRow]


def read_export(path: str | Path, sheet: str | None = None) -> Export:
    """Read every row of the denial export. Row-level problems land in row.errors."""
    workbook_path = Path(path)
    if not workbook_path.exists():
        raise ExportError(f"denial export not found: {workbook_path}")

    workbook = load_workbook(workbook_path, data_only=True, read_only=True)
    try:
        if sheet:
            if sheet not in workbook.sheetnames:
                raise ExportError(f"sheet '{sheet}' is not in {workbook_path.name} (has {workbook.sheetnames})")
            worksheet = workbook[sheet]
        else:
            worksheet = workbook[workbook.sheetnames[0]]

        rows = list(worksheet.iter_rows(values_only=True))
    finally:
        workbook.close()

    if not rows:
        raise ExportError(f"{workbook_path.name} is empty")

    headers = [_clean(cell) for cell in rows[0]]
    field_by_index: dict[int, str] = {}
    for index, header in enumerate(headers):
        field = COLUMN_MAP.get(_header_key(header))
        if field and field not in field_by_index.values():
            field_by_index[index] = field

    missing = [field for field in REQUIRED_FIELDS if field not in field_by_index.values()]
    if missing:
        raise ExportError(
            "denial export is missing these columns: "
            + ", ".join(sorted(missing))
            + f". Found: {', '.join(h for h in headers if h)}"
        )

    parsed_rows: list[DenialRow] = []
    for row_number, cells in enumerate(rows[1:], start=2):
        if all(cell is None or str(cell).strip() == "" for cell in cells):
            continue  # blank spacer row

        values: dict[str, Any] = {}
        raw: dict[str, Any] = {}
        for index, header in enumerate(headers):
            cell = cells[index] if index < len(cells) else None
            raw[header] = cell
            field = field_by_index.get(index)
            if field:
                values[field] = cell

        errors: list[str] = []

        claim_id = _clean(values.get("claim_id"))
        if not claim_id:
            errors.append("claim ID is blank")

        payer = _clean(values.get("payer"))
        if not payer:
            errors.append("payer is blank")

        dos = parse_date(values.get("dos"))
        if values.get("dos") in (None, ""):
            errors.append("date of service is blank")
        elif dos is None:
            errors.append(f"date of service not readable: {values.get('dos')!r}")

        amounts: dict[str, float] = {}
        for field, label in (("billed", "billed amount"), ("allowed", "allowed amount"), ("paid", "paid amount")):
            raw_value = values.get(field)
            try:
                amounts[field] = parse_money(raw_value)
            except (TypeError, ValueError):
                errors.append(f"{label} not a number: {raw_value!r}")
                amounts[field] = 0.0
                continue
            if raw_value in (None, "") and field == "billed":
                errors.append("billed amount is blank")

        denial_date = parse_date(values.get("denial_date"))
        try:
            days = parse_int(values.get("days_since_denial"))
        except (TypeError, ValueError):
            errors.append(f"days since denial not a number: {values.get('days_since_denial')!r}")
            days = None

        if days is None and denial_date is not None:
            days = (dt.date.today() - denial_date).days
        if days is not None and days < 0:
            errors.append(f"days since denial is negative: {days}")

        parsed_rows.append(
            DenialRow(
                claim_id=claim_id,
                payer=payer,
                dos=dos,
                billed=amounts["billed"],
                allowed=amounts["allowed"],
                paid=amounts["paid"],
                carc=_clean(values.get("carc")).upper(),
                rarc=_clean(values.get("rarc")).upper(),
                remark=_clean(values.get("remark")),
                days_since_denial=days,
                denial_date=denial_date,
                raw=raw,
                errors=errors,
                source_row=row_number,
            )
        )

    return Export(headers=[h for h in headers if h], rows=parsed_rows)
