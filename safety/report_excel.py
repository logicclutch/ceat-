"""The audit report as an Excel file: a summary sheet, then one sheet per table."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from safety.report_tables import report_tables, summary_lines

WIDEST_COLUMN = 40  # in characters


def excel_report(report: dict) -> bytes:
    book = Workbook()
    summary = book.active
    summary.title = "Summary"
    for line in summary_lines(report):
        add_row(summary, [line])
    summary["A1"].font = Font(bold=True, size=14)
    summary.column_dimensions["A"].width = 70

    for title, header, rows in report_tables(report):
        sheet = book.create_sheet(title)
        add_row(sheet, header)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            add_row(sheet, row)
        fit_columns(sheet, [header, *rows])
        sheet.freeze_panes = "A2"  # the column names stay in view when scrolling

    output = BytesIO()
    book.save(output)
    return output.getvalue()


def add_row(sheet, values: list) -> None:
    sheet.append(values)
    # Text starting with "=" would become a formula. Names typed on the web page
    # must never run as formulas, so keep all text as text.
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def fit_columns(sheet, rows: list[list]) -> None:
    for index in range(len(rows[0])):
        longest = max(len(str(row[index])) for row in rows)
        letter = get_column_letter(index + 1)
        sheet.column_dimensions[letter].width = min(longest + 2, WIDEST_COLUMN)
