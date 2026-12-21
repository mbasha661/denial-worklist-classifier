"""Tests for reading the denial export and for the value parsing it depends on."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from openpyxl import Workbook

from src.denial_export import ExportError, parse_date, parse_int, parse_money, read_export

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


@pytest.mark.parametrize(
    "raw, expected",
    [
        (1150, 1150.0),
        ("$1,150.00", 1150.0),
        ("(250.00)", -250.0),
        ("", 0.0),
        (None, 0.0),
        (" 42.5 ", 42.5),
    ],
)
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        (dt.datetime(2026, 10, 5), dt.date(2026, 10, 5)),
        ("2026-10-05", dt.date(2026, 10, 5)),
        ("05/10/2026", dt.date(2026, 10, 5)),
        ("", None),
        ("not a date", None),
    ],
)
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


def test_parse_int_handles_blank_and_text():
    assert parse_int(None) is None
    assert parse_int("") is None
    assert parse_int(47) == 47
    assert parse_int("47") == 47


def test_read_export_keeps_a_blank_code_for_the_engine_to_route(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [["CLM-1", "Bluepine Assurance", dt.date(2026, 10, 1), 500, 0, 0, "", "", "no code given", dt.date(2026, 12, 1), 20]],
    )
    export = read_export(path, "Denials")
    row = export.rows[0]
    assert row.carc == ""
    assert row.errors == []
    assert row.days_since_denial == 20


def test_read_export_flags_a_blank_claim_id(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [["", "Bluepine Assurance", dt.date(2026, 10, 1), 500, 0, 0, "CO-16", "", "", dt.date(2026, 12, 1), 20]],
    )
    row = read_export(path, "Denials").rows[0]
    assert "claim ID is blank" in row.errors


def test_read_export_flags_an_unreadable_date(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [["CLM-1", "Bluepine Assurance", "13/45/2026", 500, 0, 0, "CO-16", "", "", dt.date(2026, 12, 1), 20]],
    )
    row = read_export(path, "Denials").rows[0]
    assert any("date of service not readable" in error for error in row.errors)


def test_read_export_flags_a_blank_billed_amount(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [["CLM-1", "Bluepine Assurance", dt.date(2026, 10, 1), "", 0, 0, "CO-16", "", "", dt.date(2026, 12, 1), 20]],
    )
    row = read_export(path, "Denials").rows[0]
    assert "billed amount is blank" in row.errors


def test_read_export_skips_blank_rows(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [
            ["CLM-1", "Bluepine Assurance", dt.date(2026, 10, 1), 500, 0, 0, "CO-16", "", "", dt.date(2026, 12, 1), 20],
            [None, None, None, None, None, None, None, None, None, None, None],
        ],
    )
    assert len(read_export(path, "Denials").rows) == 1


def test_missing_columns_stop_the_run(tmp_path):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(["Claim ID", "Payer"])
    worksheet.append(["CLM-1", "Bluepine Assurance"])
    path = tmp_path / "thin.xlsx"
    workbook.save(path)
    with pytest.raises(ExportError, match="missing these columns"):
        read_export(path)


def test_missing_file_stops_the_run(tmp_path):
    with pytest.raises(ExportError, match="not found"):
        read_export(tmp_path / "nope.xlsx")


def test_missing_sheet_stops_the_run(tmp_path):
    path = write_workbook(
        tmp_path / "export.xlsx",
        [["CLM-1", "Bluepine Assurance", dt.date(2026, 10, 1), 500, 0, 0, "CO-16", "", "", dt.date(2026, 12, 1), 20]],
    )
    with pytest.raises(ExportError, match="sheet 'Other'"):
        read_export(path, "Other")
