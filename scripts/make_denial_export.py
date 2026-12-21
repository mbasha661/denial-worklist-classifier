"""Generate a synthetic payer denial export for the classifier to read.

Every claim ID, payer, amount and date is invented. The file is deterministic: the same
seed produces the same 60 rows, so the demo and the tests can rely on it.

python scripts/make_denial_export.py                 # data/input/denial_export.xlsx
python scripts/make_denial_export.py --rows 20 --out /tmp/small.xlsx
"""

from __future__ import annotations

import argparse
import datetime as dt
import random
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# The export is dated, so the file does not change from day to day.
AS_OF = dt.date(2026, 12, 21)

PAYERS = [
    ("Bluepine Assurance", 0.26),
    ("Northwind Health Plan", 0.24),
    ("MediCore Health", 0.20),
    ("Summit Care Network", 0.18),
    ("Redwood Mutual", 0.12),
]

CARC_TEXT = {
    "CO-16": "Claim/service lacks information or has submission/billing error which was not substantiated with supporting documentation.",
    "CO-18": "Exact duplicate claim/service.",
    "CO-29": "The time limit for filing has expired.",
    "CO-45": "Charge exceeds fee schedule/maximum allowable or contracted/legislated fee arrangement.",
    "CO-97": "The benefit for this service is included in the payment/allowance for another service/procedure that has already been adjudicated.",
    "CO-197": "Precertification/authorization/notification absent.",
    "CO-11": "The diagnosis is inconsistent with the procedure.",
    "CO-50": "Non-covered because the payer deems the service not a medical necessity.",
    "CO-109": "Claim/service not covered by this payer/contractor. You must send the claim to the correct payer.",
    "CO-27": "Expenses incurred after coverage terminated.",
    "PR-1": "Deductible amount.",
    "PR-96": "Non-covered charge(s).",
    "PR-204": "This service/equipment/drug is not covered under the patient's current benefit plan.",
    "CO-151": "Payment adjusted because the payer deems the information submitted does not support this many/frequency of services.",
    "CO-4": "The procedure code is inconsistent with the modifier used.",
    "CO-181": "Procedure code was invalid on the date of service.",
    "CO-119": "Benefit maximum for this time period or occurrence has been reached.",
    "CO-23": "Payment adjusted because the payer deems the information submitted does not support this many/frequency of services.",
    "CO-6": "The procedure/revenue code is inconsistent with the patient's age.",
}

RARC_TEXT = {
    "N265": "Missing/incomplete/invalid ordering provider primary identifier.",
    "MA130": "Claim contains incomplete/invalid information. A new claim must be submitted that corrects the information.",
    "N522": "Duplicate of a claim processed, or to be processed, as a crossover claim.",
    "N130": "Consult with the payer before resubmitting the claim.",
    "M127": "Missing patient medical record for this service.",
    "N30": "Patient ineligible for this service.",
    "N657": "This should be billed with the appropriate code for the service.",
    "N702": "Payment adjusted because the code billed is not correct or not covered for this service.",
    "N179": "Missing/incomplete/invalid billing provider primary identifier.",
    "N56": "Procedure code billed is not correct/valid for the service.",
}

# code -> how many rows, and the RARC codes that pair with it
PLAN = [
    ("CO-16", 8, ["N265", "MA130", "N179"]),
    ("PR-1", 7, ["", "", "N30"]),
    ("CO-45", 6, ["", "", "N702"]),
    ("CO-197", 5, ["M127", "M127", ""]),
    ("CO-97", 4, ["N522", ""]),
    ("CO-29", 4, ["MA130", ""]),
    ("CO-18", 3, ["N522"]),
    ("CO-11", 3, ["", "N657"]),
    ("CO-50", 3, ["", "M127"]),
    ("CO-109", 2, ["N30"]),
    ("CO-27", 2, [""]),
    ("PR-96", 2, ["", "N702"]),
    ("CO-151", 2, [""]),
    ("CO-4", 1, ["N56"]),
]

BILLED_AMOUNTS = [
    145.0, 210.0, 320.0, 415.5, 480.0, 525.0, 640.0, 780.0, 890.0, 1150.0,
    1240.0, 1480.0, 1725.0, 1980.0, 2260.0, 2450.0, 3100.0, 3750.0, 4400.0,
    5120.0, 6380.0, 7250.0, 8400.0, 9600.0,
]

HEADERS = [
    "Claim ID",
    "Payer",
    "DOS",
    "Billed",
    "Allowed",
    "Paid",
    "CARC",
    "RARC",
    "Remark",
    "Denial Date",
    "Days Since Denial",
]


def build_rows(seed: int = 20261221) -> list[dict]:
    rng = random.Random(seed)
    payers = [name for name, _ in PAYERS]
    weights = [weight for _, weight in PAYERS]

    rows: list[dict] = []
    claim_number = 10001

    def make_row(code: str, rarc: str, days: int) -> dict:
        nonlocal claim_number
        billed = rng.choice(BILLED_AMOUNTS)
        allowed = 0.0
        paid = 0.0
        if code.startswith("PR-1"):
            allowed = round(billed * rng.uniform(0.55, 0.80), 2)
            paid = round(max(allowed - rng.uniform(25, 180), 0.0), 2)
        elif rng.random() < 0.35:
            allowed = round(billed * rng.uniform(0.40, 0.75), 2)
            paid = round(allowed * rng.uniform(0.20, 0.80), 2)

        remark = f"{code}: {CARC_TEXT.get(code, 'Denial reason not described in the export.')}"
        if rarc:
            remark += f" {rarc}: {RARC_TEXT.get(rarc, '')}"

        dos = AS_OF - dt.timedelta(days=days + rng.randint(25, 120))
        row = {
            "Claim ID": f"CLM-2026-{claim_number}",
            "Payer": rng.choices(payers, weights=weights, k=1)[0],
            "DOS": dos,
            "Billed": billed,
            "Allowed": allowed,
            "Paid": paid,
            "CARC": code,
            "RARC": rarc,
            "Remark": remark,
            "Denial Date": AS_OF - dt.timedelta(days=days),
            "Days Since Denial": days,
        }
        claim_number += 1
        return row

    # Aging: a few very old denials, a band just over 90 days, the rest fresh.
    aged_plan = [138, 126, 121, 104, 97, 94, 91, 89, 76, 68, 61, 55, 49, 44, 38, 33, 29, 24, 21, 18, 16, 14, 12, 11]
    fresh = [9, 8, 7, 7, 6, 6, 5, 5, 4, 4, 3, 3, 2, 2]

    for code, count, rarcs in PLAN:
        for _ in range(count):
            if aged_plan and rng.random() < 0.42:
                days = aged_plan.pop(0)
            else:
                days = rng.choice(fresh)
            rows.append(make_row(code, rng.choice(rarcs), days))

    # Rows the rule table cannot answer, and rows that cannot be classified at all.
    rows.append(make_row("CO-999", "", 47))
    rows.append(make_row("CO-999", "N130", 96))
    rows.append(make_row("PR-77", "", 31))
    rows.append(make_row("", "", 58))
    rows.append(make_row("", "MA130", 12))

    bad_claim_1 = make_row("CO-16", "N265", 22)
    bad_claim_1["Claim ID"] = ""
    rows.append(bad_claim_1)

    bad_claim_2 = make_row("CO-45", "", 15)
    bad_claim_2["Claim ID"] = ""
    rows.append(bad_claim_2)

    bad_dos = make_row("CO-11", "", 26)
    bad_dos["DOS"] = "13/45/2026"
    rows.append(bad_dos)

    rng.shuffle(rows)
    return rows


def write_export(rows: list[dict], path: Path) -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Denials"
    worksheet.append(HEADERS)

    header_fill = PatternFill("solid", fgColor="1F3864")
    for column in range(1, len(HEADERS) + 1):
        cell = worksheet.cell(row=1, column=column)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row in rows:
        worksheet.append([row[header] for header in HEADERS])

    for excel_row in range(2, worksheet.max_row + 1):
        for column, header in enumerate(HEADERS, start=1):
            cell = worksheet.cell(row=excel_row, column=column)
            if header in ("Billed", "Allowed", "Paid"):
                cell.number_format = '"$"#,##0.00'
            elif header in ("DOS", "Denial Date"):
                cell.number_format = "yyyy-mm-dd"
            cell.alignment = Alignment(vertical="top")

    widths = {"Claim ID": 18, "Payer": 22, "DOS": 12, "Billed": 12, "Allowed": 12, "Paid": 12,
              "CARC": 10, "RARC": 10, "Remark": 90, "Denial Date": 13, "Days Since Denial": 12}
    for column, header in enumerate(HEADERS, start=1):
        worksheet.column_dimensions[get_column_letter(column)].width = widths[header]
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{worksheet.max_row}"

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a synthetic payer denial export.")
    parser.add_argument("--rows", type=int, default=60, help="how many rows to write (default 60)")
    parser.add_argument("--out", default="data/input/denial_export.xlsx", help="output workbook")
    parser.add_argument("--seed", type=int, default=20261221, help="random seed")
    args = parser.parse_args()

    rows = build_rows(args.seed)
    if args.rows and args.rows < len(rows):
        rows = rows[: args.rows]

    path = Path(args.out)
    write_export(rows, path)
    print(f"Wrote {len(rows)} synthetic denial rows to {path}")


if __name__ == "__main__":
    main()
