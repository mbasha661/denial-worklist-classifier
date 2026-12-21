"""Write the action worklist workbook: the classified rows, a summary and the exceptions."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.worksheet.worksheet import Worksheet

from .rules_engine import ACTIONS, ACTION_LABELS, Decision, DenialRow

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
TITLE_FONT = Font(bold=True, size=14, color="1F3864")
SECTION_FONT = Font(bold=True, size=11, color="1F3864")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
MONEY_FORMAT = '"$"#,##0.00'
DATE_FORMAT = "yyyy-mm-dd"
PRIORITY_FILLS = {
    "P1": PatternFill("solid", fgColor="F8CBAD"),
    "P2": PatternFill("solid", fgColor="FFE699"),
    "P3": PatternFill("solid", fgColor="E2EFDA"),
    "P4": PatternFill("solid", fgColor="EDEDED"),
}
MONEY_HEADERS = {"billed", "allowed", "paid", "open balance", "billed amount", "allowed amount", "paid amount"}
DATE_HEADERS = {"dos", "date of service", "denial date", "deadline date"}

EXTRA_COLUMNS = ["Action", "Reason", "Priority", "Deadline Date", "Assigned Bucket", "Open Balance", "Rule Applied"]

WORKLIST_SHEET = "Action Worklist"
SUMMARY_SHEET = "Summary"
EXCEPTIONS_SHEET = "Exceptions"


@dataclass
class ExceptionRow:
    row: DenialRow
    reason: str
    detail: str


def build_summary(results: Iterable[tuple[DenialRow, Decision]], exceptions: Iterable[ExceptionRow]) -> dict[str, Any]:
    """Counts and dollars per action, priority and bucket, worked out from the rows themselves."""
    by_action: dict[str, dict[str, float]] = {
        action: {"claims": 0, "billed": 0.0, "open_balance": 0.0} for action in ACTIONS
    }
    by_priority: dict[str, dict[str, float]] = {}
    by_bucket: dict[str, dict[str, float]] = {}
    escalated = 0
    total_billed = 0.0
    total_open = 0.0
    classified = 0

    for row, decision in results:
        classified += 1
        bucket_stats = by_action[decision.action]
        bucket_stats["claims"] += 1
        bucket_stats["billed"] = round(bucket_stats["billed"] + row.billed, 2)
        bucket_stats["open_balance"] = round(bucket_stats["open_balance"] + row.open_balance, 2)

        priority_stats = by_priority.setdefault(decision.priority, {"claims": 0, "billed": 0.0, "open_balance": 0.0})
        priority_stats["claims"] += 1
        priority_stats["billed"] = round(priority_stats["billed"] + row.billed, 2)
        priority_stats["open_balance"] = round(priority_stats["open_balance"] + row.open_balance, 2)

        bucket = by_bucket.setdefault(decision.bucket, {"claims": 0, "billed": 0.0, "open_balance": 0.0})
        bucket["claims"] += 1
        bucket["billed"] = round(bucket["billed"] + row.billed, 2)
        bucket["open_balance"] = round(bucket["open_balance"] + row.open_balance, 2)

        escalated += 1 if decision.escalated else 0
        total_billed = round(total_billed + row.billed, 2)
        total_open = round(total_open + row.open_balance, 2)

    exception_list = list(exceptions)
    return {
        "classified": classified,
        "exceptions": len(exception_list),
        "by_action": by_action,
        "by_priority": dict(sorted(by_priority.items())),
        "by_bucket": dict(sorted(by_bucket.items())),
        "escalated": escalated,
        "total_billed": total_billed,
        "total_open_balance": total_open,
    }


def _style_header(worksheet: Worksheet, row: int, column_count: int) -> None:
    for column in range(1, column_count + 1):
        cell = worksheet.cell(row=row, column=column)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    worksheet.row_dimensions[row].height = 30


def _fit_columns(worksheet: Worksheet, widths: dict[int, int]) -> None:
    for column, width in widths.items():
        worksheet.column_dimensions[get_column_letter(column)].width = width


def _set_row_heights(worksheet: Worksheet, widths: dict[int, int], wrapped_columns: dict[int, str]) -> None:
    """Grow a row until its wrapped text fits, so nothing is drawn over the row below."""
    for excel_row in range(2, worksheet.max_row + 1):
        lines = 1
        for column in wrapped_columns:
            text = str(worksheet.cell(row=excel_row, column=column).value or "")
            width = max(widths.get(column, 14), 8)
            lines = max(lines, -(-len(text) // width))
        worksheet.row_dimensions[excel_row].height = min(15 * lines + 3, 140)


def _page_setup(worksheet: Worksheet, landscape: bool = True, print_titles: str | None = None) -> None:
    """Print and PDF settings, so a printed worklist stays readable."""
    worksheet.page_setup.orientation = "landscape" if landscape else "portrait"
    worksheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0
    if print_titles:
        worksheet.print_title_rows = print_titles


def _write_worklist(workbook: Workbook, headers: list[str], results: list[tuple[DenialRow, Decision]]) -> None:
    worksheet = workbook.create_sheet(WORKLIST_SHEET)
    all_headers = headers + EXTRA_COLUMNS
    worksheet.append(all_headers)
    _style_header(worksheet, 1, len(all_headers))

    for row, decision in results:
        values = [row.raw.get(header) for header in headers]
        values += [
            decision.action_label,
            decision.reason,
            decision.priority,
            decision.deadline_date,
            decision.bucket,
            row.open_balance,
            decision.rule_applied,
        ]
        worksheet.append(values)
        excel_row = worksheet.max_row

        for column, header in enumerate(all_headers, start=1):
            cell = worksheet.cell(row=excel_row, column=column)
            cell.border = BORDER
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=header in ("Reason", "Remark", "Remarks"),
                indent=0 if header in ("Reason", "Remark", "Remarks") else 1,
            )
            key = str(header).strip().lower()
            if key in MONEY_HEADERS:
                cell.number_format = MONEY_FORMAT
            elif key in DATE_HEADERS:
                cell.number_format = DATE_FORMAT
            if key == "priority":
                cell.fill = PRIORITY_FILLS.get(decision.priority, PRIORITY_FILLS["P4"])
                cell.alignment = Alignment(horizontal="center", vertical="top")

    widths = {}
    for column, header in enumerate(all_headers, start=1):
        key = str(header).strip().lower()
        if key == "reason":
            widths[column] = 55
        elif key in ("remark", "remarks"):
            widths[column] = 45
        elif key == "rule applied":
            widths[column] = 38
        elif key in MONEY_HEADERS:
            widths[column] = 15
        elif key in DATE_HEADERS:
            widths[column] = 13
        elif key == "days since denial":
            widths[column] = 11
        elif key in ("claim id", "claim number"):
            widths[column] = 18
        elif key == "payer":
            widths[column] = 22
        elif key in ("carc", "rarc", "priority"):
            widths[column] = 9
        elif key == "assigned bucket":
            widths[column] = 16
        else:
            widths[column] = 14
    _fit_columns(worksheet, widths)
    wrapped = {
        column: header
        for column, header in enumerate(all_headers, start=1)
        if str(header).strip().lower() in ("reason", "remark", "remarks")
    }
    _set_row_heights(worksheet, widths, wrapped)
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(all_headers))}{worksheet.max_row}"
    _page_setup(worksheet, landscape=True, print_titles="1:1")


def _write_table(
    worksheet: Worksheet,
    start_row: int,
    title: str,
    label_header: str,
    rows: list[tuple[str, int, float, float]],
    total_label: str,
) -> int:
    worksheet.cell(row=start_row, column=1, value=title).font = SECTION_FONT
    header_row = start_row + 1
    headers = [label_header, "Claims", "Billed", "Open balance"]
    for column, text in enumerate(headers, start=1):
        cell = worksheet.cell(row=header_row, column=column, value=text)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
        cell.border = BORDER

    row_number = header_row
    for label, claims, billed, open_balance in rows:
        row_number += 1
        worksheet.cell(row=row_number, column=1, value=label).border = BORDER
        worksheet.cell(row=row_number, column=2, value=claims).border = BORDER
        billed_cell = worksheet.cell(row=row_number, column=3, value=billed)
        open_cell = worksheet.cell(row=row_number, column=4, value=open_balance)
        billed_cell.number_format = MONEY_FORMAT
        open_cell.number_format = MONEY_FORMAT
        billed_cell.border = BORDER
        open_cell.border = BORDER

    row_number += 1
    total_cell = worksheet.cell(row=row_number, column=1, value=total_label)
    total_cell.font = Font(bold=True)
    claims_cell = worksheet.cell(row=row_number, column=2, value=sum(row[1] for row in rows))
    claims_cell.font = Font(bold=True)
    billed_total = worksheet.cell(row=row_number, column=3, value=round(sum(row[2] for row in rows), 2))
    open_total = worksheet.cell(row=row_number, column=4, value=round(sum(row[3] for row in rows), 2))
    for cell in (billed_total, open_total):
        cell.font = Font(bold=True)
        cell.number_format = MONEY_FORMAT

    return row_number + 2


def _write_summary(workbook: Workbook, summary: dict[str, Any], run_info: dict[str, Any]) -> None:
    worksheet = workbook.create_sheet(SUMMARY_SHEET)
    worksheet.cell(row=1, column=1, value="Denial action summary").font = TITLE_FONT

    info = [
        ("Run ID", run_info.get("run_id", "")),
        ("Generated", run_info.get("generated_at", "")),
        ("Input export", run_info.get("input_file", "")),
        ("Rules file", run_info.get("rules_file", "")),
        ("Rules version", run_info.get("rules_version", "")),
        ("Rows in export", run_info.get("rows_in_export", 0)),
        ("Classified", summary["classified"]),
        ("Sent to exceptions", summary["exceptions"]),
        ("Priority escalated", summary["escalated"]),
        ("Run time", run_info.get("duration", "")),
    ]
    row = 3
    for label, value in info:
        worksheet.cell(row=row, column=1, value=label).font = Font(bold=True)
        worksheet.cell(row=row, column=2, value=value)
        row += 1

    row += 1
    action_rows = [
        (
            ACTION_LABELS[action],
            int(stats["claims"]),
            round(stats["billed"], 2),
            round(stats["open_balance"], 2),
        )
        for action, stats in summary["by_action"].items()
    ]
    row = _write_table(worksheet, row, "By action", "Action", action_rows, "Total classified")

    priority_rows = [
        (priority, int(stats["claims"]), round(stats["billed"], 2), round(stats["open_balance"], 2))
        for priority, stats in summary["by_priority"].items()
    ]
    row = _write_table(worksheet, row, "By priority", "Priority", priority_rows, "Total")

    bucket_rows = [
        (bucket, int(stats["claims"]), round(stats["billed"], 2), round(stats["open_balance"], 2))
        for bucket, stats in summary["by_bucket"].items()
    ]
    row = _write_table(worksheet, row, "By assigned bucket", "Bucket", bucket_rows, "Total")

    worksheet.cell(row=row, column=1, value="Notes").font = SECTION_FONT
    notes = [
        "Open balance is billed minus paid, so a row that paid something shows what is still owed.",
        "Priority P1 means act today. An aged denial or a large open balance moves a row up one level.",
        "Rows with a missing or unknown CARC go to human review and are listed on the Exceptions sheet.",
        "Every figure on this sheet is worked out from the rows on the Action Worklist sheet.",
    ]
    for offset, note in enumerate(notes, start=1):
        worksheet.cell(row=row + offset, column=1, value=f"- {note}")

    _fit_columns(worksheet, {1: 26, 2: 34, 3: 16, 4: 16})
    _page_setup(worksheet, landscape=False)


def _write_exceptions(workbook: Workbook, exceptions: list[ExceptionRow]) -> None:
    worksheet = workbook.create_sheet(EXCEPTIONS_SHEET)
    headers = ["Claim ID", "Payer", "DOS", "CARC", "RARC", "Exception", "Detail", "Remark", "Export row"]
    worksheet.append(headers)
    _style_header(worksheet, 1, len(headers))

    for item in exceptions:
        worksheet.append(
            [
                item.row.claim_id,
                item.row.payer,
                item.row.dos,
                item.row.carc,
                item.row.rarc,
                item.reason,
                item.detail,
                item.row.remark,
                item.row.source_row,
            ]
        )
        excel_row = worksheet.max_row
        for column in range(1, len(headers) + 1):
            cell = worksheet.cell(row=excel_row, column=column)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=column in (7, 8))
            if column == 3:
                cell.number_format = DATE_FORMAT

    widths = {1: 20, 2: 22, 3: 13, 4: 10, 5: 10, 6: 20, 7: 60, 8: 40, 9: 10}
    _fit_columns(worksheet, widths)
    _set_row_heights(worksheet, widths, {7: "Detail", 8: "Remark"})
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = f"A1:I{max(worksheet.max_row, 2)}"
    _page_setup(worksheet, landscape=True, print_titles="1:1")


def write_action_worklist(
    path: str | Path,
    headers: list[str],
    results: list[tuple[DenialRow, Decision]],
    exceptions: list[ExceptionRow],
    run_info: dict[str, Any],
) -> dict[str, Any]:
    """Write the three-sheet workbook and return the summary that went into it."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    summary = build_summary(results, exceptions)
    run_info = dict(run_info)
    run_info.setdefault("generated_at", datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"))

    workbook = Workbook()
    workbook.remove(workbook.active)
    _write_worklist(workbook, headers, results)
    _write_summary(workbook, summary, run_info)
    _write_exceptions(workbook, exceptions)
    workbook.save(output_path)

    return summary
