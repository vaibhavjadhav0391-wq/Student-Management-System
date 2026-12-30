import io
import os
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
    Paragraph,
    Spacer,
    Image as RLImage,
)

INSTITUTION_NAME = os.environ.get(
    "INSTITUTION_NAME",
    "Shreeyash College of Engineering & Technology (Polytechnic), Chh. Sambhajinagar",
)

STUDENT_EXPORT_COLUMNS = [
    ("id", "ID"),
    ("name", "Student Name"),
    ("usn", "Roll Number / USN"),
    ("class_name", "Class"),
    ("branch", "Branch"),
    ("department", "Department"),
    ("semester", "Semester"),
    ("section", "Section"),
    ("batch", "Batch"),
    ("admission_date", "Admission Date"),
    ("gender", "Gender"),
    ("dob", "Date of Birth"),
    ("blood_group", "Blood Group"),
    ("email", "Email"),
    ("phone", "Mobile Number"),
    ("address", "Address"),
    ("city", "City"),
    ("state", "State"),
    ("pincode", "Pincode"),
    ("academic_details", "Academic Details"),
    ("father_name", "Father's Name"),
    ("mother_name", "Mother's Name"),
    ("guardian_name", "Guardian Name"),
    ("parent_phone", "Parent Contact Number"),
    ("github", "GitHub"),
    ("linkedin", "LinkedIn"),
]


class NumberedCanvas(canvas.Canvas):
    """ReportLab Canvas that adds 'Page X of Y' and footer on every page."""

    def __init__(self, *args, **kwargs):
        self._footer_text = kwargs.pop("footer_text", INSTITUTION_NAME)
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_header_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_header_footer(self, page_count):
        width, height = self._pagesize
        self.saveState()
        # Top subtle line
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(15 * mm, height - 14 * mm, width - 15 * mm, height - 14 * mm)
        self.setFont("Helvetica-Bold", 8)
        self.setFillColor(colors.HexColor("#475569"))
        self.drawString(15 * mm, height - 11 * mm, self._footer_text)
        self.setFont("Helvetica", 8)
        self.drawRightString(
            width - 15 * mm,
            height - 11 * mm,
            f"Generated: {datetime.now().strftime('%d %b %Y, %I:%M %p')}",
        )

        # Bottom footer line
        self.line(15 * mm, 14 * mm, width - 15 * mm, 14 * mm)
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))
        self.drawString(15 * mm, 9 * mm, "Empowering Education with AI Technology")
        self.drawRightString(
            width - 15 * mm,
            9 * mm,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def generate_students_excel(students: list[dict], sheet_title: str = "Students") -> io.BytesIO:
    """Generate a formatted .xlsx workbook containing all/filtered student records."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]

    header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    headers = [label for _, label in STUDENT_EXPORT_COLUMNS]
    ws.append(headers)
    ws.row_dimensions[1].height = 24

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border

    for row_idx, student in enumerate(students, start=2):
        row_values = [student.get(key) if student.get(key) not in (None, "") else "-" for key, _ in STUDENT_EXPORT_COLUMNS]
        ws.append(row_values)
        ws.row_dimensions[row_idx].height = 20
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = body_font
            cell.border = thin_border
            cell.alignment = Alignment(vertical="center")
            if row_idx % 2 == 1:
                cell.fill = alt_fill

    # Auto-adjust column widths
    for col_idx, (_, label) in enumerate(STUDENT_EXPORT_COLUMNS, start=1):
        max_len = len(label)
        for row_idx in range(2, len(students) + 2):
            val = str(ws.cell(row=row_idx, column=col_idx).value or "")
            if len(val) > max_len:
                max_len = len(val)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 40)

    ws.freeze_panes = "A2"
    last_col = get_column_letter(len(headers))
    last_row = max(len(students) + 1, 2)
    ws.auto_filter.ref = f"A1:{last_col}{last_row}"

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def generate_single_student_excel(student: dict) -> io.BytesIO:
    """Generate a formatted .xlsx report for a single student."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Student Profile"

    title_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    label_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    title_font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    label_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
    val_font = Font(name="Calibri", size=11, color="1E293B")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    ws.merge_cells("A1:B1")
    ws["A1"] = f"Student Profile Report - {student.get('name', '')} ({student.get('usn', '')})"
    ws["A1"].fill = title_fill
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.append(["Field", "Details"])
    for col in ("A2", "B2"):
        ws[col].fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
        ws[col].font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        ws[col].alignment = Alignment(horizontal="left", vertical="center")

    for idx, (key, label) in enumerate(STUDENT_EXPORT_COLUMNS, start=3):
        val = student.get(key)
        val_str = str(val) if val not in (None, "") else "-"
        ws.append([label, val_str])
        ws.row_dimensions[idx].height = 22
        c_label = ws.cell(row=idx, column=1)
        c_val = ws.cell(row=idx, column=2)
        c_label.fill = label_fill
        c_label.font = label_font
        c_label.border = thin_border
        c_val.font = val_font
        c_val.border = thin_border

    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 55

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def generate_students_pdf(
    students: list[dict],
    report_title: str = "Complete Student Records Report",
    filter_summary: str = "",
) -> io.BytesIO:
    """Generate a multi-page landscape PDF report of all/filtered students."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()
    inst_style = ParagraphStyle(
        "InstTitle", parent=styles["Heading1"], alignment=TA_CENTER,
        fontSize=15, textColor=colors.HexColor("#0F172A"), spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "SubTitle", parent=styles["Normal"], alignment=TA_CENTER,
        fontSize=11, textColor=colors.HexColor("#334155"), spaceAfter=8,
    )
    meta_style = ParagraphStyle(
        "Meta", parent=styles["Normal"], alignment=TA_LEFT,
        fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=10,
    )
    cell_style = ParagraphStyle(
        "Cell", parent=styles["Normal"], fontSize=8, leading=10,
        textColor=colors.HexColor("#1E293B"),
    )

    elements = [
        Paragraph(INSTITUTION_NAME, inst_style),
        Paragraph(report_title, sub_style),
        Paragraph(
            f"<b>Report Date:</b> {datetime.now().strftime('%d %b %Y, %I:%M %p')} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Total Students:</b> {len(students)}"
            + (f" &nbsp;&nbsp;|&nbsp;&nbsp; <b>Filters:</b> {filter_summary}" if filter_summary else ""),
            meta_style,
        ),
    ]

    if not students:
        elements.append(Paragraph("No student records match the selected criteria.", styles["Normal"]))
    else:
        table_data = [[
            "S.No", "Name", "Roll No / USN", "Class", "Branch",
            "Dept", "Sem", "Gender", "Phone", "Email", "City",
        ]]
        for idx, s in enumerate(students, start=1):
            table_data.append([
                str(idx),
                Paragraph(str(s.get("name") or "-"), cell_style),
                str(s.get("usn") or "-"),
                str(s.get("class_name") or "-"),
                Paragraph(str(s.get("branch") or "-"), cell_style),
                str(s.get("department") or "-"),
                str(s.get("semester") or "-"),
                str(s.get("gender") or "-"),
                str(s.get("phone") or "-"),
                Paragraph(str(s.get("email") or "-"), cell_style),
                Paragraph(str(s.get("city") or "-"), cell_style),
            ])

        col_widths = [26, 95, 70, 52, 95, 40, 28, 42, 65, 110, 55]
        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8.5),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("FONTSIZE", (0, 1), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        elements.append(table)

    doc.build(
        elements,
        canvasmaker=lambda *args, **kwargs: NumberedCanvas(
            *args, footer_text=INSTITUTION_NAME, **kwargs
        ),
    )
    buffer.seek(0)
    return buffer


def generate_student_qr_png(qr_data: str) -> io.BytesIO:
    """Generate a crisp PNG QR code image in memory for a student ID or verification URL."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(qr_data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#141312", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def generate_single_student_pdf(
    student: dict,
    photo_abs_path: str | None = None,
    verify_url: str | None = None,
) -> io.BytesIO:
    """Generate a professional individual student profile PDF with optional photo and QR code."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "Title", parent=styles["Heading1"], alignment=TA_CENTER,
        fontSize=16, textColor=colors.HexColor("#0F172A"), spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "Sub", parent=styles["Normal"], alignment=TA_CENTER,
        fontSize=10, textColor=colors.HexColor("#475569"), spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "Sec", parent=styles["Heading2"], fontSize=11,
        textColor=colors.HexColor("#1E3A5F"), spaceBefore=8, spaceAfter=4,
    )

    elements = [
        Paragraph(INSTITUTION_NAME, subtitle_style),
        Paragraph("INDIVIDUAL STUDENT PROFILE REPORT", title_style),
        Spacer(1, 6),
    ]

    # Header block with optional photo and scannable QR code
    photo_cell = Paragraph("No Photo", styles["Normal"])
    if photo_abs_path and os.path.exists(photo_abs_path):
        try:
            photo_cell = RLImage(photo_abs_path, width=26 * mm, height=26 * mm)
        except Exception:
            pass

    qr_payload = verify_url or str(student.get("usn", ""))
    qr_cell = Paragraph("QR", styles["Normal"])
    try:
        qr_buf = generate_student_qr_png(qr_payload)
        qr_cell = RLImage(qr_buf, width=26 * mm, height=26 * mm)
    except Exception:
        pass

    summary_text = Paragraph(
        f"<b><font size='13'>{student.get('name', '-')}</font></b><br/>"
        f"<b>Roll Number / USN:</b> {student.get('usn', '-')}<br/>"
        f"<b>Class:</b> {student.get('class_name') or '-'} &nbsp;|&nbsp; "
        f"<b>Branch:</b> {student.get('branch') or '-'}<br/>"
        f"<b>Department:</b> {student.get('department', '-')} &nbsp;|&nbsp; "
        f"<b>Semester:</b> {student.get('semester', '-')} &nbsp;|&nbsp; "
        f"<b>Section:</b> {student.get('section', '-')}",
        styles["Normal"],
    )
    header_table = Table([[photo_cell, summary_text, qr_cell]], colWidths=[32 * mm, 110 * mm, 32 * mm])
    header_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("ALIGN", (2, 0), (2, 0), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(header_table)
    elements.append(Spacer(1, 8))

    def _add_section(title, rows):
        elements.append(Paragraph(title, section_style))
        t = Table(rows, colWidths=[52 * mm, 122 * mm])
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9.5),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#1E293B")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 6))

    _add_section("Student Information", [
        ["Name", student.get("name") or "-"],
        ["Roll No", (student.get("academic_details") or "").replace("Roll No:", "").strip() or "-"],
        ["Division", student.get("section") or "-"],
        ["Class", student.get("class_name") or "-"],
        ["Enrollment No", student.get("usn") or "-"],
        ["Branch", student.get("branch") or student.get("department") or "-"],
        ["Mobile Number", student.get("phone") or "-"],
        ["Email", student.get("email") or "-"],
        ["Gender", student.get("gender") or "-"],
        ["Academic Year", "2026-27"],
        ["State", student.get("state") or "Maharashtra"],
    ])

    _add_section("Parent / Guardian Information", [
        ["Father's Name", student.get("father_name") or "-"],
        ["Mother's Name", student.get("mother_name") or "-"],
        ["Guardian Name", student.get("guardian_name") or student.get("father_name") or "-"],
        ["Parent Contact Number", student.get("parent_phone") or "-"],
    ])

    doc.build(
        elements,
        canvasmaker=lambda *args, **kwargs: NumberedCanvas(
            *args, footer_text=INSTITUTION_NAME, **kwargs
        ),
    )
    buffer.seek(0)
    return buffer
