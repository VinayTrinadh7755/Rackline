from io import BytesIO

from openpyxl import Workbook
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from rackline.services.reporting import carrier_scorecard, overview, queue

CURRENCY = '"$"#,##0.00;("$"#,##0.00)'


def add_sheet(sheet, headings, rows, formats=None):
    sheet.append(headings)
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="273440")
        sheet.column_dimensions[get_column_letter(cell.column)].width = max(19, len(cell.value) + 4)
    for column, number_format in (formats or {}).items():
        for cell in sheet[column][1:]:
            cell.number_format = number_format


def workbook_bytes(db):
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    data = overview(db)
    add_sheet(summary, ("Invoice", "Carrier", "Disposition", "Lines", "Billed", "Payable"), [
        (row["invoice"].invoice_number, row["carrier"].name, row["status"], len(row["lines"]),
         row["invoice"].total_amount, row["payable"]) for row in data["invoices"]
    ], {"E": CURRENCY, "F": CURRENCY})
    summary.append(("Total", "", "", data["lines"], data["total"],
                    sum(row["payable"] for row in data["invoices"])))
    for cell in summary[summary.max_row]:
        cell.font = Font(bold=True)
    summary[f"E{summary.max_row}"].number_format = CURRENCY
    summary[f"F{summary.max_row}"].number_format = CURRENCY
    exceptions = workbook.create_sheet("Exceptions")
    add_sheet(exceptions, ("BOL", "Invoice", "Carrier", "Failed rules", "Disposition", "Dollar delta"), [
        (row["line"].bol_number, row["invoice"].invoice_number, row["carrier"].name,
         ", ".join(rule.rule_code for rule in row["rules"]), row["line"].disposition, row["risk"])
        for row in queue(db)
    ], {"F": CURRENCY})
    if exceptions.max_row > 1:
        exceptions.conditional_formatting.add(f"F2:F{exceptions.max_row}", DataBarRule(
            start_type="num", start_value=0, end_type="max", color="DBA642",
        ))
    scores = workbook.create_sheet("Carrier scorecard")
    add_sheet(scores, ("Carrier", "SCAC", "Invoice lines", "Exception rate", "Mean volume variance",
                       "Dollars disputed", "CI-weighted gallons"), [
        (row["carrier"], row["scac"], row["lines"], row["exception_rate"], row["mean_volume_variance"],
         row["dollars_disputed"], row["ci_weighted_gallons"]) for row in carrier_scorecard(db)
    ], {"D": "0.0%", "E": "0.00%", "F": CURRENCY, "G": "#,##0.00"})
    result = BytesIO()
    workbook.save(result)
    return result.getvalue()
