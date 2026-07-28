"""
Builds a polished PDF meeting report with ReportLab — styled to echo the
app's own "studio console" theme (brass rule, ledger-style transcript
appendix) rather than a generic default report look.
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from config import THEME

BRASS = colors.HexColor(THEME["brass"])
INK = colors.HexColor("#1f1c17")
MUTED = colors.HexColor("#6b6558")
DANGER = colors.HexColor(THEME["danger"])
TEAL = colors.HexColor(THEME["teal"])

_PRIORITY_COLORS = {"High": DANGER, "Medium": BRASS, "Low": TEAL}

styles = getSampleStyleSheet()

title_style = ParagraphStyle("MinuteTitle", parent=styles["Title"], fontSize=26,
                              textColor=INK, fontName="Helvetica-Bold", spaceAfter=0)
eyebrow_style = ParagraphStyle("Eyebrow", parent=styles["Normal"], fontSize=10.5,
                                textColor=BRASS, fontName="Helvetica-Bold",
                                spaceAfter=4, tracking=1)
meta_style = ParagraphStyle("Meta", parent=styles["Normal"], fontSize=9.5,
                             textColor=MUTED, spaceAfter=2)
section_style = ParagraphStyle("Section", parent=styles["Heading2"], fontSize=13,
                                textColor=INK, fontName="Helvetica-Bold",
                                spaceBefore=16, spaceAfter=6)
body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=10.2,
                             textColor=colors.HexColor("#2b2620"), leading=15, alignment=TA_LEFT)
bullet_style = ParagraphStyle("Bullet", parent=body_style, leftIndent=14, spaceAfter=4)
transcript_style = ParagraphStyle("Transcript", parent=styles["Normal"], fontSize=8.7,
                                   fontName="Courier", textColor=colors.HexColor("#3a352c"),
                                   leading=12.5)
timestamp_style = ParagraphStyle("Timestamp", parent=transcript_style,
                                  textColor=BRASS, fontName="Courier-Bold")


def _priority_chip(priority: str) -> Table:
    color = _PRIORITY_COLORS.get(priority, MUTED)
    t = Table([[priority]], colWidths=[0.7 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), color),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _action_items_table(action_items: list) -> Table:
    header = ["Task", "Owner", "Deadline", "Priority"]
    data = [header]
    for item in action_items:
        data.append([
            Paragraph(item["task"], body_style),
            Paragraph(item["owner"] or "Unassigned", body_style),
            Paragraph(item["deadline"] or "—", body_style),
            _priority_chip(item["priority"]),
        ])

    table = Table(data, colWidths=[3.1 * inch, 1.3 * inch, 1.0 * inch, 0.9 * inch], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f1e7")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d8d2c4")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return table


def build_report(
    output_path: Path,
    title: str,
    created_at: str,
    duration_label: str,
    language: str,
    summary: str,
    key_decisions: list[str],
    action_items: list[dict],
    transcript_segments: list[tuple[str, str]],
) -> Path:
    """
    Renders the full meeting report PDF.

    transcript_segments: list of (timestamp_str, text) tuples for the appendix.
    action_items: list of dicts with keys task/owner/deadline/priority.
    """
    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        topMargin=0.85 * inch, bottomMargin=0.75 * inch,
        leftMargin=0.85 * inch, rightMargin=0.85 * inch,
        title=title,
    )
    story = []

    # --- Header ---
    story.append(Paragraph("MINUTE · MEETING REPORT", eyebrow_style))
    story.append(Paragraph(title, title_style))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=2, color=BRASS))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"Recorded: {created_at}   |   Duration: {duration_label}   |   Language: {language}", meta_style))
    story.append(Spacer(1, 10))

    # --- Executive summary ---
    story.append(Paragraph("EXECUTIVE SUMMARY", section_style))
    story.append(Paragraph(summary or "No summary available.", body_style))

    # --- Key decisions ---
    if key_decisions:
        story.append(Paragraph("KEY DECISIONS", section_style))
        for d in key_decisions:
            story.append(Paragraph(f"&bull;&nbsp;&nbsp;{d}", bullet_style))

    # --- Action items ---
    story.append(Paragraph("ACTION ITEMS", section_style))
    if action_items:
        story.append(_action_items_table(action_items))
    else:
        story.append(Paragraph("No action items were detected in this meeting.", body_style))

    # --- Transcript appendix ---
    story.append(PageBreak())
    story.append(Paragraph("APPENDIX · FULL TRANSCRIPT", eyebrow_style))
    story.append(HRFlowable(width="100%", thickness=1, color=BRASS))
    story.append(Spacer(1, 10))
    for ts, text in transcript_segments:
        row = Table(
            [[Paragraph(ts, timestamp_style), Paragraph(text, transcript_style)]],
            colWidths=[0.65 * inch, 5.5 * inch],
        )
        row.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(row)

    doc.build(story)
    return output_path
