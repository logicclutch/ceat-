"""The audit report as a PDF: the summary, then each table."""

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from safety.report_tables import report_tables, summary_lines

CEAT_BLUE = colors.HexColor("#003da5")
TABLE_STYLE = TableStyle([
    ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
    ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("BACKGROUND", (0, 0), (-1, 0), CEAT_BLUE),
    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef2f8")]),
    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c5cfdc")),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
])


def pdf_report(report: dict) -> bytes:
    styles = getSampleStyleSheet()
    lines = summary_lines(report)
    # Paragraphs read <b> and & as markup, so names typed on the web page are escaped.
    story = [Paragraph(escape(lines[0]), styles["Title"])]
    story += [Paragraph(escape(line), styles["Normal"]) for line in lines[1:]]

    for title, header, rows in report_tables(report):
        story += [Spacer(1, 14), Paragraph(escape(title), styles["Heading2"])]
        if not rows:
            story.append(Paragraph("No events.", styles["Normal"]))
            continue
        # Table cells are plain text, not markup.
        table = Table([header, *[[str(cell) for cell in row] for row in rows]], repeatRows=1)
        table.hAlign = "LEFT"
        table.setStyle(TABLE_STYLE)
        story.append(table)

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), title=lines[0])
    document.build(story)
    return output.getvalue()
