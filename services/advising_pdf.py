from collections import defaultdict
from html import escape
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    CondPageBreak,
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


NAVY = colors.HexColor("#001626")
TEAL = colors.HexColor("#087F78")
TEXT = colors.HexColor("#263B4A")
MUTED = colors.HexColor("#627789")
GRID = colors.HexColor("#D7E1E6")
PALE = colors.HexColor("#F1F6F8")


def _display(value):
    if value is None or str(value).strip() == "":
        return "-"
    return str(value)


def _grade(value):
    if value is None or str(value).strip() == "":
        return "-"
    if isinstance(value, (int, float)):
        return f"{value:.2f}"
    return str(value)


def _term_for_subject(subject):
    year = _display(subject.get("year_level"))
    semester = _display(subject.get("semester"))
    if year == "-" or semester == "-":
        return "-"
    return f"Year {year} / Semester {semester}"


def build_advising_pdf(student, result, load, history, prepared_at):
    """Build a read-only PDF snapshot from the current advising data."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=17 * mm,
        bottomMargin=20 * mm,
        title=f"Student Academic Record - {student['student_id']}",
        author="CurricTrack",
    )

    sample = getSampleStyleSheet()
    styles = {
        "brand": ParagraphStyle(
            "CurricTrackBrand",
            parent=sample["Normal"],
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=18,
            textColor=TEAL,
            spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "CurricTrackSubtitle",
            parent=sample["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=MUTED,
            spaceAfter=9,
        ),
        "title": ParagraphStyle(
            "AcademicRecordTitle",
            parent=sample["Title"],
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=23,
            alignment=TA_CENTER,
            textColor=NAVY,
            spaceAfter=4,
        ),
        "prepared": ParagraphStyle(
            "PreparedDate",
            parent=sample["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            alignment=TA_CENTER,
            textColor=MUTED,
            spaceAfter=12,
        ),
        "section": ParagraphStyle(
            "AcademicRecordSection",
            parent=sample["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13,
            textColor=NAVY,
            spaceBefore=5,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "AcademicRecordBody",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=TEXT,
        ),
        "label": ParagraphStyle(
            "AcademicRecordLabel",
            parent=sample["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10.5,
            textColor=NAVY,
        ),
        "small": ParagraphStyle(
            "AcademicRecordSmall",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=9.5,
            textColor=MUTED,
        ),
        "header": ParagraphStyle(
            "AcademicRecordTableHeader",
            parent=sample["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=9,
            textColor=colors.white,
        ),
    }

    def paragraph(value, style="body"):
        safe_value = escape(_display(value)).replace("\n", "<br/>")
        return Paragraph(safe_value, styles[style])

    def make_table(headers, rows, widths):
        data = [[paragraph(header, "header") for header in headers]]
        data.extend([[paragraph(value) for value in row] for row in rows])
        table = LongTable(
            data,
            colWidths=[document.width * width for width in widths],
            repeatRows=1,
            hAlign="LEFT",
            splitByRow=1,
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("GRID", (0, 0), (-1, -1), 0.35, GRID),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return table

    story = [
        paragraph("CurricTrack", "brand"),
        paragraph("CURRICULUM CHECKLIST AND PREREQUISITE ADVISOR", "subtitle"),
        paragraph("Student Academic Record", "title"),
        paragraph(f"Prepared: {prepared_at.strftime('%B %d, %Y')}", "prepared"),
        paragraph("Student information", "section"),
    ]

    student_rows = [
        [paragraph("Student name", "label"), paragraph(student["full_name"]),
         paragraph("Student ID", "label"), paragraph(student["student_id"])],
        [paragraph("Program", "label"), paragraph(student["program"]),
         paragraph("Year level", "label"), paragraph(student["year_level"])],
    ]
    student_table = Table(
        student_rows,
        colWidths=[document.width * width for width in (0.18, 0.38, 0.16, 0.28)],
        hAlign="LEFT",
    )
    student_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("GRID", (0, 0), (-1, -1), 0.35, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([student_table, Spacer(1, 8), paragraph("Academic progress summary", "section")])
    summary = make_table(
        ["Completed subjects", "Currently enrolled", "Eligible subjects", "Remaining subjects"],
        [[
            len(result["completed"]),
            len(result["current_subjects"]),
            len(result["eligible"]),
            len(result["remaining"]),
        ]],
        [0.25, 0.25, 0.25, 0.25],
    )
    story.extend([summary, Spacer(1, 8)])

    subjects = {}
    for subject in result["completed_subjects"] + result["remaining_subjects"]:
        subjects[subject["subject_code"]] = subject

    history_by_code = defaultdict(list)
    for record in history:
        history_by_code[record["subject_code"]].append(record)

    def matching_records(subject_code, statuses=None):
        records = history_by_code.get(subject_code, [])
        if statuses is None:
            return records
        return [record for record in records if record["status"] in statuses]

    def joined_record_value(records, key, formatter=_display):
        values = list(dict.fromkeys(formatter(record.get(key)) for record in records))
        return ", ".join(value for value in values if value != "-") or "-"

    def subject_term(subject):
        return _term_for_subject(subject)

    def add_section(title, headers, rows, widths, empty_message):
        story.extend([CondPageBreak(24 * mm), paragraph(title, "section")])
        if rows:
            story.append(make_table(headers, rows, widths))
        else:
            story.append(paragraph(empty_message, "small"))
        story.append(Spacer(1, 8))

    history_rows = []
    for record in history:
        subject = subjects.get(record["subject_code"], {})
        history_rows.append([
            record["subject_code"],
            subject.get("title", "-"),
            record["status"].replace("_", " ").title(),
            _grade(record.get("grade")),
            _display(record.get("term")),
        ])
    add_section(
        "Imported grade history",
        ["Subject code", "Subject", "Status", "Final grade", "Academic term"],
        history_rows,
        [0.14, 0.30, 0.16, 0.12, 0.28],
        "No imported grade records found.",
    )

    completed_rows = []
    for subject in result["completed_subjects"]:
        records = matching_records(subject["subject_code"], {"completed"})
        completed_rows.append([
            subject["subject_code"],
            subject["title"],
            subject["units"],
            subject_term(subject),
            joined_record_value(records, "grade", _grade),
            joined_record_value(records, "term"),
        ])
    add_section(
        "Completed subjects",
        ["Code", "Subject", "Units", "Curriculum term", "Grade", "Academic term"],
        completed_rows,
        [0.12, 0.28, 0.08, 0.18, 0.10, 0.24],
        "No completed subjects yet.",
    )

    current_rows = []
    for subject in result["current_subjects"]:
        records = matching_records(subject["subject_code"], {"ongoing", "enrolled"})
        current_rows.append([
            subject["subject_code"],
            subject["title"],
            subject["units"],
            subject_term(subject),
            joined_record_value(records, "status", lambda value: _display(value).replace("_", " ").title()),
            joined_record_value(records, "grade", _grade),
            joined_record_value(records, "term"),
        ])
    add_section(
        "Currently enrolled subjects",
        ["Code", "Subject", "Units", "Curriculum term", "Status", "Grade", "Academic term"],
        current_rows,
        [0.11, 0.24, 0.07, 0.17, 0.12, 0.08, 0.21],
        "No current subjects.",
    )

    eligible_rows = []
    for group in result["eligible_by_term"]:
        for subject in group["subjects"]:
            eligible_rows.append([
                subject["subject_code"],
                subject["title"],
                subject["units"],
                group["label"],
                ", ".join(subject.get("prerequisites", [])) or "None",
            ])
    add_section(
        "Eligible subjects to take next",
        ["Code", "Subject", "Units", "Academic term", "Prerequisites"],
        eligible_rows,
        [0.13, 0.27, 0.08, 0.28, 0.24],
        "No eligible subjects currently identified.",
    )

    if result["retake_subjects"]:
        retake_rows = [[
            subject["subject_code"],
            subject["title"],
            subject["units"],
            subject_term(subject),
            joined_record_value(
                matching_records(subject["subject_code"], {"failed", "completed"}),
                "grade",
                _grade,
            ),
        ] for subject in result["retake_subjects"]]
        add_section(
            "Subjects requiring a retake",
            ["Code", "Subject", "Units", "Curriculum term", "Recorded grade(s)"],
            retake_rows,
            [0.13, 0.32, 0.09, 0.20, 0.26],
            "No retakes required.",
        )

    if result["blocked_subjects"]:
        blocked_rows = [[
            subject["subject_code"],
            subject["title"],
            subject["units"],
            ", ".join(subject["missing_prerequisites"]),
        ] for subject in result["blocked_subjects"]]
        add_section(
            "Blocked by prerequisite",
            ["Code", "Subject", "Units", "Missing prerequisite(s)"],
            blocked_rows,
            [0.14, 0.32, 0.10, 0.44],
            "No subjects are blocked by prerequisites.",
        )

    remaining_rows = []
    for subject in result["remaining_subjects"]:
        records = matching_records(subject["subject_code"])
        remaining_rows.append([
            subject["subject_code"],
            subject["title"],
            subject["units"],
            subject_term(subject),
            joined_record_value(records, "grade", _grade),
            joined_record_value(records, "term"),
        ])
    add_section(
        "Remaining curriculum checklist",
        ["Code", "Subject", "Units", "Curriculum term", "Recorded grade(s)", "Academic term"],
        remaining_rows,
        [0.12, 0.27, 0.08, 0.18, 0.13, 0.22],
        "All curriculum subjects have been completed.",
    )

    story.extend([
        CondPageBreak(24 * mm),
        paragraph("Unit-load check", "section"),
        paragraph(
            f"Current enrolled units: {_display(load['units'])} / {_display(load['max_units'])}. "
            + ("Within the configured limit." if load["within_limit"]
               else "Above the configured limit; review with the program chair."),
        ),
        Spacer(1, 16),
    ])
    signature_table = Table(
        [["", "", ""],
         ["Student signature", "Academic adviser signature", "Program chair (if required)"]],
        colWidths=[document.width / 3] * 3,
        rowHeights=[20, 22],
    )
    signature_table.setStyle(TableStyle([
        ("LINEABOVE", (0, 1), (-1, 1), 0.6, MUTED),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("TEXTCOLOR", (0, 1), (-1, 1), MUTED),
        ("FONTSIZE", (0, 1), (-1, 1), 7),
    ]))
    story.extend([
        signature_table,
        Spacer(1, 10),
        paragraph(
            "This report is generated from imported academic records and the current curriculum "
            "setup. It is an advising aid; final enrollment approval remains subject to "
            "institutional policies and official records.",
            "small",
        ),
    ])

    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(GRID)
        canvas.setLineWidth(0.5)
        canvas.line(doc.leftMargin, 14 * mm, A4[0] - doc.rightMargin, 14 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(doc.leftMargin, 9 * mm, "CurricTrack - Student Academic Record")
        canvas.drawRightString(A4[0] - doc.rightMargin, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    buffer.seek(0)
    return buffer
