"""End-to-end tests: a small export in, a three-sheet workbook out."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from src.config import load_rules
from src.denial_export import read_export
from src.rules_engine import RulesEngine
from src.worklist import ExceptionRow, build_summary, write_action_worklist

RUN_DATE = dt.date(2026, 12, 21)
HEADERS = ["Claim ID", "Payer", "DOS", "Billed", "Allowed", "Paid", "CARC", "RARC", "Remark", "Denial Date", "Days Since Denial"]


def write_workbook(path: Path, rows: list[list]) -> Path:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Denials"
    worksheet.append(HEADERS)
    for row in rows:
        worksheet.append(row)
    workbook.save(path)
    return path


@pytest.fixture()
def classified(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [
            ["CLM-1", "Redwood Mutual", dt.date(2026, 10, 1), 500, 0, 0, "CO-16", "N265", "missing info", dt.date(2026, 12, 1), 20],
            ["CLM-2", "Redwood Mutual", dt.date(2026, 9, 1), 1200, 0, 0, "PR-1", "", "deductible", dt.date(2026, 8, 1), 142],
            ["CLM-3", "Redwood Mutual", dt.date(2026, 10, 1), 900, 0, 0, "CO-999", "", "unknown", dt.date(2026, 12, 1), 20],
            ["", "Redwood Mutual", dt.date(2026, 10, 1), 900, 0, 0, "CO-16", "", "no id", dt.date(2026, 12, 1), 20],
        ],
    )
    export = read_export(path, "Denials")
    engine = RulesEngine(load_rules("config/rules.yaml"))
    results = []
    exceptions = []
    for row in export.rows:
        if row.errors:
            exceptions.append(ExceptionRow(row=row, reason="data_error", detail="; ".join(row.errors)))
            continue
        decision = engine.classify(row, RUN_DATE)
        results.append((row, decision))
        if decision.exception_flag:
            exceptions.append(ExceptionRow(row=row, reason=decision.exception_flag, detail="no rule"))
    return export, results, exceptions


def test_workbook_has_the_three_sheets(classified, tmp_path):
    export, results, exceptions = classified
    out = tmp_path / "out.xlsx"
    write_action_worklist(out, export.headers, results, exceptions, {"run_id": "TEST-1"})
    workbook = load_workbook(out)
    assert workbook.sheetnames == ["Action Worklist", "Summary", "Exceptions"]


def test_worklist_keeps_the_original_columns_and_adds_the_action_columns(classified, tmp_path):
    export, results, exceptions = classified
    out = tmp_path / "out.xlsx"
    write_action_worklist(out, export.headers, results, exceptions, {"run_id": "TEST-1"})
    sheet = load_workbook(out)["Action Worklist"]
    headers = [cell.value for cell in sheet[1]]
    for header in export.headers:
        assert header in headers
    for header in ["Action", "Reason", "Priority", "Deadline Date", "Assigned Bucket", "Open Balance"]:
        assert header in headers
    assert sheet.max_row == 1 + len(results)


def test_summary_counts_and_dollars_match_the_rows(classified, tmp_path):
    export, results, exceptions = classified
    out = tmp_path / "out.xlsx"
    summary = write_action_worklist(out, export.headers, results, exceptions, {"run_id": "TEST-1"})
    assert summary["classified"] == 3
    assert summary["exceptions"] == 2
    assert summary["by_action"]["resubmit"]["claims"] == 1
    assert summary["by_action"]["patient_responsibility"]["claims"] == 1
    assert summary["by_action"]["human_review"]["claims"] == 1
    assert summary["total_billed"] == pytest.approx(2600.0)
    assert summary["total_open_balance"] == pytest.approx(2600.0)


def test_aged_row_is_escalated_in_the_summary(classified):
    _, results, _ = classified
    summary = build_summary(results, [])
    assert summary["escalated"] >= 1
    assert summary["by_priority"]["P1"]["claims"] >= 1


def test_exceptions_sheet_lists_the_rows_that_need_a_person(classified, tmp_path):
    export, results, exceptions = classified
    out = tmp_path / "out.xlsx"
    write_action_worklist(out, export.headers, results, exceptions, {"run_id": "TEST-1"})
    sheet = load_workbook(out)["Exceptions"]
    reasons = [sheet.cell(row=row, column=6).value for row in range(2, sheet.max_row + 1)]
    assert "data_error" in reasons
    assert "unknown_carc" in reasons
    assert sheet.max_row == 1 + len(exceptions)


def test_every_worklist_row_has_an_action_a_priority_and_a_deadline(classified, tmp_path):
    export, results, exceptions = classified
    out = tmp_path / "out.xlsx"
    write_action_worklist(out, export.headers, results, exceptions, {"run_id": "TEST-1"})
    sheet = load_workbook(out)["Action Worklist"]
    headers = [cell.value for cell in sheet[1]]
    for row in range(2, sheet.max_row + 1):
        record = {headers[column - 1]: sheet.cell(row=row, column=column).value for column in range(1, len(headers) + 1)}
        assert record["Action"]
        assert record["Reason"]
        assert record["Priority"] in {"P1", "P2", "P3", "P4"}
        assert record["Deadline Date"]
        assert record["Assigned Bucket"]
