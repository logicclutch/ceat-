from datetime import date, datetime
from io import BytesIO

import openpyxl

from safety.report_excel import excel_report
from safety.report_pdf import pdf_report
from safety.report_tables import report_tables, summary_lines
from safety.shifts import make_shifts
from safety.trends import make_trends

SHIFTS = make_shifts([{"name": "A", "start": "06:00"}, {"name": "B", "start": "18:00"}])

EVENT = {
    "id": 7,
    "time": "2026-12-16T09:30:00",
    "camera": "mixer_1",
    "area": "Mixing",
    "label": "no helmet",
    "score": 0.9,
    "alerts": 3,
    "review": "confirmed",
    "reviewed_by": "Asha",
    "shift": "A",
}


def make_report(events=(EVENT,), area=None):
    return {
        "area": area,
        "made_at": datetime(2026, 12, 24, 9, 5),
        "made_by": "Asha",
        "days": 7,
        "trends": make_trends(list(events), date(2026, 12, 14), 7, SHIFTS),
        "reviews": {"new": 4, "confirmed": len(events), "false_alarm": 2},
        "events": list(events),
    }


def test_summary_says_what_was_counted_and_what_was_not():
    lines = summary_lines(make_report())

    assert lines[0] == "CEAT Safety Watch: audit report"
    assert "Period: 2026-12-14 to 2026-12-20 (7 days)" in lines
    assert "Area: whole plant" in lines
    assert "Made: 2026-12-24 09:05 by Asha" in lines
    assert "Confirmed events: 1" in lines
    assert "Not counted, marked as false alarms: 2" in lines
    assert "Not counted, not reviewed yet: 4" in lines
    assert "Last 7 days: 1. The 7 days before: 0." in lines


def test_summary_names_the_area_and_the_week_on_week_change():
    report = make_report(area="Curing")
    report["trends"]["week_on_week"] = {"this_week": 3, "last_week": 4, "change_percent": -25}

    lines = summary_lines(report)

    assert "Area: Curing" in lines
    assert "Last 7 days: 3. The 7 days before: 4. Change: -25%." in lines


def test_tables_hold_every_part_of_the_report():
    tables = {title: (header, rows) for title, header, rows in report_tables(make_report())}

    assert list(tables) == [
        "By check", "By area", "By type", "By shift", "By week", "By day", "Events",
    ]
    header, rows = tables["By check"]
    assert ["PPE missing", 1] in rows
    header, rows = tables["By shift"]
    assert header[0] == "Shift"
    assert rows[0][:4] == ["A", "06:00", 12.0, 1]
    header, rows = tables["Events"]
    assert rows == [[7, "2026-12-16 09:30", "A", "mixer_1", "Mixing", "no helmet", 0.9, 3, "Asha"]]
    assert len(tables["By day"][1]) == 7


def test_excel_report_has_a_summary_and_a_sheet_per_table():
    book = openpyxl.load_workbook(BytesIO(excel_report(make_report())))

    assert book.sheetnames == [
        "Summary", "By check", "By area", "By type", "By shift", "By week", "By day", "Events",
    ]
    assert book["Summary"]["A1"].value == "CEAT Safety Watch: audit report"
    events = book["Events"]
    assert [cell.value for cell in events[1]][:3] == ["ID", "Started", "Shift"]
    assert [cell.value for cell in events[2]][:2] == [7, "2026-12-16 09:30"]
    assert events["G2"].value == 0.9  # numbers stay numbers, so Excel can add them up


def test_excel_keeps_text_that_looks_like_a_formula_as_text():
    sneaky = EVENT | {"camera": "=HYPERLINK(\"http://example.com\")"}

    book = openpyxl.load_workbook(BytesIO(excel_report(make_report([sneaky]))))

    cell = book["Events"]["D2"]
    assert cell.data_type == "s"
    assert cell.value == sneaky["camera"]


def test_pdf_report_is_a_pdf():
    pdf = pdf_report(make_report())

    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 1000


def test_pdf_report_copes_with_no_events_and_odd_text():
    odd = EVENT | {"area": "Mixing <b>& Curing</b>"}

    assert pdf_report(make_report([])).startswith(b"%PDF-")
    assert pdf_report(make_report([odd], area="<Mixing>")).startswith(b"%PDF-")
