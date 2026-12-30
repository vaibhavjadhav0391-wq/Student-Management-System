import io
import json
import math
import os
import uuid
from datetime import datetime
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify,
    send_file,
    Response,
)
from werkzeug.utils import secure_filename
from PIL import Image
from dotenv import load_dotenv
import csv
import pandas as pd

load_dotenv()

from modules.db import init_db, get_db_connection
from modules.auth import (
    authenticate_admin,
    login_required,
    authenticate_student,
    student_login_required,
)
from modules.search import (
    smart_search_students,
    get_filtered_students,
    get_filter_options,
    normalize_search_query,
)
from modules.voice import transcribe_audio_file
from modules.ai_assistant import ask_groq_student_assistant
from modules.reports import (
    generate_students_excel,
    generate_single_student_excel,
    generate_students_pdf,
    generate_single_student_pdf,
    generate_student_qr_png,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads", "photos")
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "smart-ai-student-system-secret-2026")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB max upload
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
init_db()


@app.template_filter("highlight")
def highlight_filter(value, query):
    """Highlight matched search terms safely in server-rendered HTML."""
    from markupsafe import Markup, escape
    import re as _re

    text = "" if value is None else str(value)
    escaped = str(escape(text))
    if not query or not text:
        return Markup(escaped)

    terms = []
    for cand in normalize_search_query(str(query)):
        for tok in cand.split():
            if len(tok) >= 2 and tok not in terms:
                terms.append(tok)
    if not terms:
        return Markup(escaped)

    terms.sort(key=len, reverse=True)
    pattern = _re.compile("(" + "|".join(_re.escape(t) for t in terms) + ")", _re.IGNORECASE)
    highlighted = pattern.sub(r'<mark class="search-highlight">\1</mark>', escaped)
    return Markup(highlighted)


def _allowed_image(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def _save_student_photo(file_storage) -> tuple[str | None, str | None]:
    """Validate and save uploaded student photo. Returns (relative_path, error_message)."""
    if not file_storage or not file_storage.filename:
        return None, None
    filename = secure_filename(file_storage.filename)
    if not _allowed_image(filename):
        return None, "Invalid image format. Allowed formats: PNG, JPG, JPEG, WEBP."
    try:
        img = Image.open(file_storage.stream)
        img.verify()
        file_storage.stream.seek(0)
    except Exception:
        return None, "Uploaded file is not a valid image."

    ext = filename.rsplit(".", 1)[1].lower()
    unique_name = f"student_{uuid.uuid4().hex[:12]}.{ext}"
    save_path = os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
    file_storage.save(save_path)
    return f"uploads/photos/{unique_name}", None


def _extract_filter_params(args) -> dict:
    return {
        "search": args.get("search", "").strip(),
        "department": args.get("department", "").strip(),
        "branch": args.get("branch", "").strip(),
        "class_name": args.get("class_name", "").strip(),
        "gender": args.get("gender", "").strip(),
        "admission_year": args.get("admission_year", "").strip(),
        "sort": args.get("sort", "").strip(),
    }


def _build_filter_summary(filters: dict) -> str:
    parts = []
    labels = {
        "search": "Search",
        "department": "Department",
        "branch": "Branch",
        "class_name": "Class",
        "gender": "Gender",
        "admission_year": "Admission Year",
    }
    for k, label in labels.items():
        if filters.get(k):
            parts.append(f"{label}: {filters[k]}")
    return ", ".join(parts)


def _get_analytics_data() -> dict:
    """Compute all dashboard and analytics statistics dynamically from SQLite."""
    conn = get_db_connection()

    total_students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_classes = conn.execute(
        "SELECT COUNT(DISTINCT class_name) FROM students WHERE class_name != ''"
    ).fetchone()[0]
    total_branches = conn.execute(
        "SELECT COUNT(DISTINCT branch) FROM students WHERE branch != ''"
    ).fetchone()[0]
    total_departments = conn.execute(
        "SELECT COUNT(DISTINCT department) FROM students WHERE department != ''"
    ).fetchone()[0]

    male_students = conn.execute(
        "SELECT COUNT(*) FROM students WHERE gender = 'Male'"
    ).fetchone()[0]
    female_students = conn.execute(
        "SELECT COUNT(*) FROM students WHERE gender = 'Female'"
    ).fetchone()[0]
    other_students = conn.execute(
        "SELECT COUNT(*) FROM students WHERE gender = 'Other'"
    ).fetchone()[0]
    final_year_students = conn.execute(
        "SELECT COUNT(*) FROM students WHERE semester IN (7, 8)"
    ).fetchone()[0]

    recent_students = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM students ORDER BY id DESC LIMIT 6"
        ).fetchall()
    ]

    class_stats = [
        {"label": r[0] or "Unassigned", "count": r[1]}
        for r in conn.execute(
            "SELECT class_name, COUNT(*) FROM students GROUP BY class_name ORDER BY COUNT(*) DESC"
        ).fetchall()
    ]

    branch_stats = [
        {"label": r[0] or "Unassigned", "count": r[1]}
        for r in conn.execute(
            "SELECT branch, COUNT(*) FROM students GROUP BY branch ORDER BY COUNT(*) DESC"
        ).fetchall()
    ]

    department_stats = [
        {"label": r[0] or "Unassigned", "count": r[1]}
        for r in conn.execute(
            "SELECT department, COUNT(*) FROM students GROUP BY department ORDER BY COUNT(*) DESC"
        ).fetchall()
    ]

    gender_stats = [
        {"label": r[0] or "Unknown", "count": r[1]}
        for r in conn.execute(
            "SELECT gender, COUNT(*) FROM students GROUP BY gender ORDER BY COUNT(*) DESC"
        ).fetchall()
    ]

    admission_year_stats = [
        {"label": r[0] or "Unknown", "count": r[1]}
        for r in conn.execute(
            "SELECT CASE WHEN admission_date != '' THEN substr(admission_date, 1, 4) ELSE 'Unknown' END AS yr, COUNT(*) "
            "FROM students GROUP BY yr ORDER BY yr ASC"
        ).fetchall()
    ]

    conn.close()
    return {
        "total_students": total_students,
        "total_classes": total_classes,
        "total_branches": total_branches,
        "total_departments": total_departments,
        "male_students": male_students,
        "female_students": female_students,
        "other_students": other_students,
        "final_year_students": final_year_students,
        "recent_students": recent_students,
        "class_stats": class_stats,
        "branch_stats": branch_stats,
        "department_stats": department_stats,
        "gender_stats": gender_stats,
        "admission_year_stats": admission_year_stats,
    }


# -----------------------------------
# Public Routes
# -----------------------------------
@app.route("/")
def home():
    conn = get_db_connection()
    total_students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_departments = conn.execute(
        "SELECT COUNT(DISTINCT department) FROM students WHERE department != ''"
    ).fetchone()[0]
    conn.close()
    return render_template(
        "index.html",
        total_students=total_students,
        total_departments=total_departments,
    )


@app.route("/search")
@login_required
def search_page():
    q = request.args.get("q", "").strip()
    results = []
    if q:
        conn = get_db_connection()
        all_students = [dict(r) for r in conn.execute("SELECT * FROM students").fetchall()]
        conn.close()
        results = smart_search_students(q, all_students)
    return render_template("search.html", query=q, results=results)


@app.route("/api/search")
@login_required
def api_search():
    q = request.args.get("q", "").strip()
    conn = get_db_connection()
    all_students = [dict(r) for r in conn.execute("SELECT * FROM students").fetchall()]
    conn.close()
    results = smart_search_students(q, all_students) if q else all_students[:20]
    payload = [
        {
            "id": s["id"],
            "name": s["name"],
            "usn": s["usn"],
            "class_name": s.get("class_name", ""),
            "branch": s.get("branch", ""),
            "department": s["department"],
            "semester": s["semester"],
            "section": s["section"],
            "phone": s["phone"],
            "email": s["email"],
            "photo": s.get("photo", ""),
            "score": s.get("_match_score", 100),
        }
        for s in results[:25]
    ]
    return jsonify({
        "query": q,
        "highlight_terms": normalize_search_query(q) if q else [],
        "count": len(results),
        "results": payload,
    })


@app.route("/api/voice-search", methods=["POST"])
@login_required
def api_voice_search():
    if "audio" not in request.files:
        return jsonify({"error": "No audio file received. Please check microphone permissions."}), 400

    audio_file = request.files["audio"]
    language = request.form.get("language", "auto").strip().lower()

    try:
        transcription = transcribe_audio_file(audio_file, language=language)
    except Exception as exc:
        return jsonify({"error": f"Voice recognition failed: {str(exc)}"}), 500

    recognized_text = transcription.get("text", "").strip()
    if not recognized_text:
        return jsonify({
            "recognized_text": "",
            "language": transcription.get("language", language),
            "count": 0,
            "results": [],
            "message": "Could not hear any speech clearly. Please try speaking again.",
        })

    conn = get_db_connection()
    all_students = [dict(r) for r in conn.execute("SELECT * FROM students").fetchall()]
    conn.close()

    matches = smart_search_students(recognized_text, all_students)
    payload = [
        {
            "id": s["id"],
            "name": s["name"],
            "usn": s["usn"],
            "class_name": s.get("class_name", ""),
            "branch": s.get("branch", ""),
            "department": s["department"],
            "semester": s["semester"],
            "section": s["section"],
            "phone": s["phone"],
            "email": s["email"],
            "photo": s.get("photo", ""),
            "score": s.get("_match_score", 100),
        }
        for s in matches[:25]
    ]

    return jsonify({
        "recognized_text": recognized_text,
        "highlight_terms": normalize_search_query(recognized_text),
        "language": transcription.get("language", language),
        "engine": transcription.get("engine", "local"),
        "count": len(matches),
        "results": payload,
        "message": "" if matches else f"No student found matching '{recognized_text}'.",
    })


@app.route("/api/ai-assistant", methods=["POST"])
@login_required
def api_ai_assistant():
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    if not question:
        return jsonify({"ok": False, "error": "Please enter a question for the AI assistant."}), 400

    conn = get_db_connection()
    all_students = [dict(r) for r in conn.execute("SELECT * FROM students").fetchall()]
    conn.close()

    result = ask_groq_student_assistant(question, all_students)
    status_code = 200 if result.get("ok") else 500
    return jsonify(result), status_code


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact")
def contact():
    return render_template("contact.html")


# -----------------------------------
# Admin Authentication
# -----------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or not password:
            flash("Please enter both username and password.", "danger")
            return render_template("login.html")

        admin = authenticate_admin(username, password)
        if admin:
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]
            session["admin_name"] = admin["full_name"]
            flash(f"Welcome back, {admin['full_name']}!", "success")
            next_url = request.args.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect(url_for("dashboard"))
        else:
            flash("Invalid username or password. Please try again.", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("home"))


# -----------------------------------
# Student Portal (Self-Service Only)
# -----------------------------------
@app.route("/download-sample-rollcall")
@login_required
def download_sample_rollcall():
    """Download a clean Excel template for importing roll-call lists."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Roll Call Template"
    ws.append(["Enrollment No", "Student Name", "Mobile Number", "Email", "Roll No"])
    ws.append(["2301230001", "Aarav Sharma", "9823012345", "aarav@college.edu", "1"])
    ws.append(["2301230002", "Sneha Patil", "9823012346", "", "2"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="roll_call_template.xlsx",
    )


@app.route("/import-students", methods=["GET", "POST"])
@login_required
def import_students():
    """Bulk import students from an Excel (.xlsx/.xls) or CSV roll-call list."""
    if request.method == "POST":
        department = request.form.get("department", "").strip()
        branch = request.form.get("branch", "").strip() or department
        class_name = request.form.get("class_name", "").strip()
        semester = request.form.get("semester", "1").strip()
        section = request.form.get("section", "A").strip().upper()
        batch = request.form.get("batch", "").strip()
        file = request.files.get("rollcall_file")

        if not department or not class_name or not file or not file.filename:
            flash("Please select Department, Year/Class, and upload an Excel or CSV file.", "danger")
            return render_template("import_students.html")

        fname = file.filename.lower()
        try:
            if fname.endswith(".csv"):
                df = pd.read_csv(file, dtype=str).fillna("")
            elif fname.endswith((".xlsx", ".xls")):
                df = pd.read_excel(file, dtype=str).fillna("")
            else:
                flash("Unsupported file format. Please upload .xlsx, .xls, or .csv.", "danger")
                return render_template("import_students.html")
        except Exception as exc:
            flash(f"Could not read file: {str(exc)}", "danger")
            return render_template("import_students.html")

        # Flexible column detection for roll-call sheets
        col_map = {str(c).strip().lower(): c for c in df.columns}

        def _find_col(candidates):
            for key in candidates:
                for low, orig in col_map.items():
                    if key in low:
                        return orig
            return None

        col_usn = _find_col(["enrollment", "enrol", "usn", "prn", "reg", "id"])
        col_name = _find_col(["student name", "name", "student"])
        col_phone = _find_col(["mobile", "phone", "contact", "number", "no."])
        col_email = _find_col(["email", "mail"])
        col_roll = _find_col(["roll"])
        col_gender = _find_col(["gender", "sex"])

        if not col_name or not (col_usn or col_roll):
            flash("Your file must contain at least 'Enrollment No' (or 'Roll No') and 'Name' columns.", "danger")
            return render_template("import_students.html")

        conn = get_db_connection()
        added = 0
        skipped = 0
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for _, row in df.iterrows():
            name = str(row[col_name]).strip()
            usn = str(row[col_usn]).strip().upper() if col_usn else ""
            if not usn and col_roll:
                usn = f"{class_name}-{str(row[col_roll]).strip()}".upper()
            if not name or not usn or name.lower() == "nan" or usn.lower() == "nan":
                skipped += 1
                continue

            phone = str(row[col_phone]).strip() if col_phone else ""
            if phone.lower() == "nan":
                phone = ""
            email = str(row[col_email]).strip() if col_email else ""
            if email.lower() == "nan":
                email = ""
            gender = str(row[col_gender]).strip() if col_gender else "Other"
            if gender.lower() == "nan" or not gender:
                gender = "Other"
            roll_note = f"Roll No: {str(row[col_roll]).strip()}" if col_roll and str(row[col_roll]).strip() not in ("", "nan") else ""

            exists = conn.execute("SELECT id FROM students WHERE UPPER(usn) = ?", (usn,)).fetchone()
            if exists:
                skipped += 1
                continue

            conn.execute(
                """
                INSERT INTO students (
                    name, usn, gender, dob, blood_group,
                    email, phone, address, city, state, pincode,
                    department, semester, section, batch,
                    father_name, mother_name, parent_phone,
                    github, linkedin,
                    class_name, branch, admission_date, academic_details, photo, created_at
                ) VALUES (
                    ?,?,?,?,?,
                    ?,?,?,?,?,?,
                    ?,?,?,?,
                    ?,?,?,
                    ?,?,
                    ?,?,?,?,?,?
                )
                """,
                (
                    name, usn, gender, "", "",
                    email, phone, "", "", "", "",
                    department, int(semester), section, batch,
                    "", "", "",
                    "", "",
                    class_name, branch, "", roll_note, "", now_str,
                ),
            )
            added += 1

        conn.commit()
        conn.close()
        flash(f"Roll call imported: {added} student(s) added, {skipped} skipped (duplicates or blank rows).", "success")
        return redirect(url_for("students", department=department, class_name=class_name))

    return render_template("import_students.html")


@app.route("/student-login", methods=["GET", "POST"])
def student_login():
    if session.get("student_id"):
        return redirect(url_for("my_profile"))

    if request.method == "POST":
        usn = request.form.get("usn", "").strip().upper()
        secret = request.form.get("dob", "").strip()
        if not usn or not secret:
            flash("Please enter your Enrollment No / USN and Date of Birth or Mobile Number.", "danger")
            return render_template("student_login.html")

        student = authenticate_student(usn, secret)
        if student:
            session.clear()
            session["student_id"] = student["id"]
            session["student_usn"] = student["usn"]
            session["student_name"] = student["name"]
            flash(f"Welcome, {student['name']}!", "success")
            return redirect(url_for("my_profile"))
        else:
            flash("Invalid Enrollment No / USN or Date of Birth / Mobile Number.", "danger")

    return render_template("student_login.html")


@app.route("/student-logout")
def student_logout():
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("home"))


@app.route("/my-profile")
@student_login_required
def my_profile():
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM students WHERE id = ?", (session["student_id"],)
    ).fetchone()
    req_row = conn.execute(
        "SELECT * FROM profile_change_requests WHERE student_id = ? ORDER BY id DESC LIMIT 1",
        (session["student_id"],),
    ).fetchone()
    conn.close()
    if not row:
        session.clear()
        flash("Student record not found.", "danger")
        return redirect(url_for("student_login"))
    latest_request = None
    if req_row:
        latest_request = dict(req_row)
        try:
            latest_request["changes_dict"] = json.loads(latest_request.get("requested_changes") or "{}")
        except Exception:
            latest_request["changes_dict"] = {}
    return render_template("my_profile.html", student=dict(row), latest_request=latest_request)


@app.route("/my-profile/request-edit", methods=["POST"])
@student_login_required
def my_profile_request_edit():
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM students WHERE id = ?", (session["student_id"],)
    ).fetchone()
    if not row:
        conn.close()
        session.clear()
        return redirect(url_for("student_login"))

    student = dict(row)
    editable_fields = [
        "name", "gender", "phone", "email", "city", "state",
        "class_name", "branch", "section", "semester",
        "father_name", "mother_name", "guardian_name", "parent_phone",
    ]
    changes = {}
    for field in editable_fields:
        new_val = request.form.get(field, "").strip()
        old_val = str(student.get(field) or "").strip()
        if field == "semester" and new_val:
            try:
                new_val = str(int(new_val))
            except ValueError:
                continue
        if new_val and new_val != old_val:
            changes[field] = new_val

    new_roll = request.form.get("roll_no", "").strip()
    old_roll = (student.get("academic_details") or "").replace("Roll No:", "").strip()
    if new_roll and new_roll != old_roll:
        changes["academic_details"] = f"Roll No: {new_roll}"

    reason = request.form.get("reason", "").strip()

    if not changes:
        conn.close()
        flash("No changes detected in your information.", "info")
        return redirect(url_for("my_profile"))

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing_pending = conn.execute(
        "SELECT id FROM profile_change_requests WHERE student_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
        (student["id"],),
    ).fetchone()

    if existing_pending:
        conn.execute(
            """
            UPDATE profile_change_requests
            SET student_name = ?, requested_changes = ?, reason = ?, created_at = ?
            WHERE id = ?
            """,
            (student["name"], json.dumps(changes), reason, now_str, existing_pending["id"]),
        )
    else:
        conn.execute(
            """
            INSERT INTO profile_change_requests
            (student_id, student_usn, student_name, requested_changes, reason, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (student["id"], student["usn"], student["name"], json.dumps(changes), reason, now_str),
        )

    conn.commit()
    conn.close()
    flash("Your correction request has been sent to the Admin for approval. Your profile will update once approved.", "success")
    return redirect(url_for("my_profile"))


@app.route("/my-profile/pdf")
@student_login_required
def my_profile_pdf():
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM students WHERE id = ?", (session["student_id"],)
    ).fetchone()
    conn.close()
    if not row:
        return redirect(url_for("student_login"))

    student = dict(row)
    photo_abs = None
    if student.get("photo"):
        candidate = os.path.join(BASE_DIR, "static", student["photo"])
        if os.path.exists(candidate):
            photo_abs = candidate

    verify_url = request.url_root.rstrip("/") + url_for("verify_student_qr", usn=student["usn"])
    pdf_io = generate_single_student_pdf(student, photo_abs_path=photo_abs, verify_url=verify_url)
    safe_usn = secure_filename(student["usn"]) or "my_profile"
    return send_file(
        pdf_io,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{safe_usn}_Profile.pdf",
    )


@app.route("/my-profile/excel")
@student_login_required
def my_profile_excel():
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM students WHERE id = ?", (session["student_id"],)
    ).fetchone()
    conn.close()
    if not row:
        return redirect(url_for("student_login"))

    student = dict(row)
    excel_io = generate_single_student_excel(student)
    safe_usn = secure_filename(student["usn"]) or "my_profile"
    return send_file(
        excel_io,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"{safe_usn}_Profile.xlsx",
    )


# -----------------------------------
# Admin Dashboard & Analytics
# -----------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    stats = _get_analytics_data()
    conn = get_db_connection()
    pending_requests_count = conn.execute(
        "SELECT COUNT(*) FROM profile_change_requests WHERE status = 'pending'"
    ).fetchone()[0]
    conn.close()
    return render_template("dashboard.html", pending_requests_count=pending_requests_count, **stats)


@app.route("/student-qr/<path:usn>")
def student_qr_image(usn):
    is_admin = bool(session.get("admin_id"))
    is_owner = bool(session.get("student_id") and str(session.get("student_usn", "")).strip() == usn.strip())
    if not (is_admin or is_owner):
        return Response("Forbidden", status=403)
    verify_url = request.url_root.rstrip("/") + url_for("verify_student_qr", usn=usn.strip())
    qr_io = generate_student_qr_png(verify_url)
    return send_file(qr_io, mimetype="image/png")


@app.route("/verify-student/<path:usn>")
def verify_student_qr(usn):
    clean_usn = usn.strip()
    if session.get("admin_id"):
        conn = get_db_connection()
        row = conn.execute("SELECT id FROM students WHERE UPPER(usn) = UPPER(?)", (clean_usn,)).fetchone()
        conn.close()
        if not row:
            flash(f"No student found for Enrollment No '{clean_usn}'.", "danger")
            return redirect(url_for("qr_scanner_page"))
        return redirect(url_for("student_profile", id=row["id"], verified="1"))

    if session.get("student_id") and str(session.get("student_usn", "")).strip().upper() == clean_usn.upper():
        return redirect(url_for("my_profile"))

    flash("Please sign in as Admin to verify student ID cards.", "warning")
    return redirect(url_for("login", next=url_for("verify_student_qr", usn=clean_usn)))


@app.route("/qr-scanner")
@login_required
def qr_scanner_page():
    return render_template("qr_scanner.html")


@app.route("/api/verify-qr")
@login_required
def api_verify_qr():
    raw_code = (request.args.get("code") or "").strip()
    if not raw_code:
        return jsonify({"ok": False, "error": "Empty QR code."}), 400

    # Support full URL (e.g. https://host/verify-student/24511510357) or plain USN
    if "/verify-student/" in raw_code:
        candidate = raw_code.split("/verify-student/")[-1].split("?")[0].strip("/")
    else:
        candidate = raw_code

    conn = get_db_connection()
    row = conn.execute("SELECT * FROM students WHERE UPPER(usn) = UPPER(?)", (candidate,)).fetchone()
    if not row and candidate.isdigit():
        row = conn.execute("SELECT * FROM students WHERE id = ?", (int(candidate),)).fetchone()
    conn.close()

    if not row:
        return jsonify({"ok": False, "error": f"No student record found for '{candidate}'."}), 404

    s = dict(row)
    return jsonify({
        "ok": True,
        "student": {
            "id": s["id"],
            "name": s["name"],
            "usn": s["usn"],
            "department": s["department"],
            "class_name": s.get("class_name", ""),
            "branch": s.get("branch", ""),
            "semester": s["semester"],
            "section": s["section"],
            "phone": s["phone"],
            "email": s["email"],
            "gender": s.get("gender", ""),
            "photo": s.get("photo", ""),
            "profile_url": url_for("student_profile", id=s["id"], verified="1"),
        },
    })


@app.route("/change-requests")
@login_required
def change_requests_page():
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT * FROM profile_change_requests ORDER BY CASE WHEN status = 'pending' THEN 0 ELSE 1 END, id DESC"
    ).fetchall()
    student_ids = list({r["student_id"] for r in rows})
    students_map = {}
    if student_ids:
        placeholders = ",".join("?" for _ in student_ids)
        for s in conn.execute(f"SELECT * FROM students WHERE id IN ({placeholders})", student_ids).fetchall():
            students_map[s["id"]] = dict(s)
    conn.close()

    field_labels = {
        "name": "Full Name",
        "gender": "Gender",
        "phone": "Mobile Number",
        "email": "Email",
        "city": "City",
        "state": "State",
        "class_name": "Class",
        "branch": "Branch",
        "section": "Division",
        "semester": "Semester",
        "father_name": "Father's Name",
        "mother_name": "Mother's Name",
        "guardian_name": "Guardian Name",
        "parent_phone": "Parent Contact Number",
        "academic_details": "Roll No / Academic Details",
    }

    pending_requests = []
    history_requests = []
    for r in rows:
        item = dict(r)
        try:
            changes = json.loads(item.get("requested_changes") or "{}")
        except Exception:
            changes = {}
        current_student = students_map.get(item["student_id"], {})
        diffs = []
        for k, new_val in changes.items():
            diffs.append({
                "field": k,
                "label": field_labels.get(k, k.replace("_", " ").title()),
                "old_val": current_student.get(k, "-"),
                "new_val": new_val,
            })
        item["diffs"] = diffs
        if item["status"] == "pending":
            pending_requests.append(item)
        else:
            history_requests.append(item)

    return render_template(
        "change_requests.html",
        pending_requests=pending_requests,
        history_requests=history_requests,
    )


@app.route("/change-requests/<int:req_id>/approve", methods=["POST"])
@login_required
def approve_change_request(req_id):
    conn = get_db_connection()
    req_row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ?", (req_id,)).fetchone()
    if not req_row:
        conn.close()
        flash("Change request not found.", "danger")
        return redirect(url_for("change_requests_page"))

    req_data = dict(req_row)
    if req_data["status"] != "pending":
        conn.close()
        flash("This request has already been reviewed.", "info")
        return redirect(url_for("change_requests_page"))

    try:
        changes = json.loads(req_data.get("requested_changes") or "{}")
    except Exception:
        changes = {}

    allowed_cols = {
        "name", "gender", "phone", "email", "city", "state",
        "class_name", "branch", "section", "semester",
        "father_name", "mother_name", "guardian_name", "parent_phone", "academic_details",
    }
    updates = []
    params = []
    for col, val in changes.items():
        if col in allowed_cols:
            updates.append(f"{col} = ?")
            params.append(int(val) if col == "semester" else val)

    if updates:
        params.append(req_data["student_id"])
        conn.execute(f"UPDATE students SET {', '.join(updates)} WHERE id = ?", params)

    admin_name = session.get("admin_name") or session.get("admin_username") or "Admin"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    admin_note = request.form.get("admin_note", "").strip()
    conn.execute(
        """
        UPDATE profile_change_requests
        SET status = 'approved', admin_note = ?, reviewed_at = ?, reviewed_by = ?
        WHERE id = ?
        """,
        (admin_note, now_str, admin_name, req_id),
    )
    conn.commit()
    conn.close()
    flash(f"Approved and applied changes for {req_data['student_name']} ({req_data['student_usn']}).", "success")
    return redirect(url_for("change_requests_page"))


@app.route("/change-requests/<int:req_id>/reject", methods=["POST"])
@login_required
def reject_change_request(req_id):
    conn = get_db_connection()
    req_row = conn.execute("SELECT * FROM profile_change_requests WHERE id = ?", (req_id,)).fetchone()
    if not req_row:
        conn.close()
        flash("Change request not found.", "danger")
        return redirect(url_for("change_requests_page"))

    admin_name = session.get("admin_name") or session.get("admin_username") or "Admin"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    admin_note = request.form.get("admin_note", "").strip() or "Rejected by administrator"
    conn.execute(
        """
        UPDATE profile_change_requests
        SET status = 'rejected', admin_note = ?, reviewed_at = ?, reviewed_by = ?
        WHERE id = ?
        """,
        (admin_note, now_str, admin_name, req_id),
    )
    conn.commit()
    conn.close()
    flash(f"Rejected change request for {req_row['student_name']}.", "warning")
    return redirect(url_for("change_requests_page"))


@app.route("/analytics")
@login_required
def analytics():
    stats = _get_analytics_data()
    return render_template("analytics.html", **stats)


# -----------------------------------
# Student Management (CRUD)
# -----------------------------------
@app.route("/students")
@login_required
def students():
    filters = _extract_filter_params(request.args)
    page = request.args.get("page", 1, type=int)
    per_page = 15

    matched = get_filtered_students(filters)
    total_students = len(matched)
    total_pages = max(1, math.ceil(total_students / per_page))
    page = max(1, min(page, total_pages))
    offset = (page - 1) * per_page
    paginated_students = matched[offset : offset + per_page]

    filter_options = get_filter_options()
    return render_template(
        "students.html",
        students=paginated_students,
        total_students=total_students,
        filters=filters,
        filter_options=filter_options,
        page=page,
        total_pages=total_pages,
        per_page=per_page,
    )


@app.route("/add-student", methods=["GET", "POST"])
@login_required
def add_student():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        usn = request.form.get("usn", "").strip().upper()
        gender = request.form.get("gender", "").strip()
        dob = request.form.get("dob", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        city = request.form.get("city", "").strip()
        state = request.form.get("state", "").strip()
        pincode = request.form.get("pincode", "").strip()
        department = request.form.get("department", "").strip()
        semester = request.form.get("semester", "1").strip()
        section = request.form.get("section", "A").strip().upper()
        batch = request.form.get("batch", "").strip()
        class_name = request.form.get("class_name", "").strip()
        branch = request.form.get("branch", "").strip()
        admission_date = request.form.get("admission_date", "").strip()
        academic_details = request.form.get("academic_details", "").strip()
        father_name = request.form.get("father_name", "").strip()
        mother_name = request.form.get("mother_name", "").strip()
        guardian_name = request.form.get("guardian_name", "").strip()
        parent_phone = request.form.get("parent_phone", "").strip()
        github = request.form.get("github", "").strip()
        linkedin = request.form.get("linkedin", "").strip()

        if not name or not usn or not department:
            flash("Please fill in all required fields (Student Name, Enrollment No / USN, Department).", "danger")
            return render_template("add_students.html")

        photo_path, photo_err = _save_student_photo(request.files.get("photo"))
        if photo_err:
            flash(photo_err, "danger")
            return render_template("add_students.html")

        conn = get_db_connection()
        existing = conn.execute("SELECT id FROM students WHERE usn = ?", (usn,)).fetchone()
        if existing:
            conn.close()
            flash(f"A student with Roll Number / USN '{usn}' already exists.", "danger")
            return render_template("add_students.html")

        try:
            conn.execute(
                """
                INSERT INTO students (
                    name, usn, gender, dob, blood_group,
                    email, phone, address, city, state, pincode,
                    department, semester, section, batch,
                    father_name, mother_name, guardian_name, parent_phone,
                    github, linkedin,
                    class_name, branch, admission_date, academic_details, photo, created_at
                ) VALUES (
                    ?,?,?,?,?,
                    ?,?,?,?,?,?,
                    ?,?,?,?,
                    ?,?,?,?,
                    ?,?,
                    ?,?,?,?,?,?
                )
                """,
                (
                    name, usn, gender, dob, blood_group,
                    email, phone, address, city, state, pincode,
                    department, int(semester), section, batch,
                    father_name, mother_name, guardian_name, parent_phone,
                    github, linkedin,
                    class_name, branch, admission_date, academic_details,
                    photo_path or "", datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )
            conn.commit()
            flash(f"Student '{name}' ({usn}) added successfully!", "success")
            return redirect(url_for("students"))
        except Exception as exc:
            conn.rollback()
            flash(f"Database error: {str(exc)}", "danger")
        finally:
            conn.close()

    return render_template("add_students.html")


@app.route("/edit-student/<int:id>", methods=["GET", "POST"])
@login_required
def edit_student(id):
    conn = get_db_connection()
    student = conn.execute("SELECT * FROM students WHERE id = ?", (id,)).fetchone()
    if not student:
        conn.close()
        flash("Student not found.", "danger")
        return redirect(url_for("students"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        usn = request.form.get("usn", "").strip().upper()
        gender = request.form.get("gender", "").strip()
        dob = request.form.get("dob", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        city = request.form.get("city", "").strip()
        state = request.form.get("state", "").strip()
        pincode = request.form.get("pincode", "").strip()
        department = request.form.get("department", "").strip()
        semester = request.form.get("semester", "1").strip()
        section = request.form.get("section", "A").strip().upper()
        batch = request.form.get("batch", "").strip()
        class_name = request.form.get("class_name", "").strip()
        branch = request.form.get("branch", "").strip()
        admission_date = request.form.get("admission_date", "").strip()
        academic_details = request.form.get("academic_details", "").strip()
        father_name = request.form.get("father_name", "").strip()
        mother_name = request.form.get("mother_name", "").strip()
        guardian_name = request.form.get("guardian_name", "").strip()
        parent_phone = request.form.get("parent_phone", "").strip()
        github = request.form.get("github", "").strip()
        linkedin = request.form.get("linkedin", "").strip()

        dup = conn.execute(
            "SELECT id FROM students WHERE usn = ? AND id != ?", (usn, id)
        ).fetchone()
        if dup:
            conn.close()
            flash(f"Another student already uses Roll Number / USN '{usn}'.", "danger")
            return render_template("edit_student.html", student=dict(student))

        photo_path = student["photo"] or ""
        new_photo, photo_err = _save_student_photo(request.files.get("photo"))
        if photo_err:
            conn.close()
            flash(photo_err, "danger")
            return render_template("edit_student.html", student=dict(student))
        if new_photo:
            photo_path = new_photo

        try:
            conn.execute(
                """
                UPDATE students SET
                    name=?, usn=?, gender=?, dob=?, blood_group=?,
                    email=?, phone=?, address=?, city=?, state=?, pincode=?,
                    department=?, semester=?, section=?, batch=?,
                    father_name=?, mother_name=?, guardian_name=?, parent_phone=?,
                    github=?, linkedin=?,
                    class_name=?, branch=?, admission_date=?, academic_details=?, photo=?
                WHERE id=?
                """,
                (
                    name, usn, gender, dob, blood_group,
                    email, phone, address, city, state, pincode,
                    department, int(semester), section, batch,
                    father_name, mother_name, guardian_name, parent_phone,
                    github, linkedin,
                    class_name, branch, admission_date, academic_details, photo_path,
                    id,
                ),
            )
            conn.commit()
            flash(f"Student '{name}' updated successfully!", "success")
            return redirect(url_for("student_profile", id=id))
        except Exception as exc:
            conn.rollback()
            flash(f"Database error: {str(exc)}", "danger")
        finally:
            conn.close()

    student_dict = dict(student)
    conn.close()
    return render_template("edit_student.html", student=student_dict)


@app.route("/student-profile/<int:id>")
@login_required
def student_profile(id):
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM students WHERE id = ?", (id,)).fetchone()
    conn.close()
    if not row:
        flash("Student record not found.", "danger")
        return redirect(url_for("students"))
    return render_template("student_profile.html", student=dict(row))


@app.route("/delete-student/<int:id>", methods=["POST", "GET"])
@login_required
def delete_student(id):
    conn = get_db_connection()
    row = conn.execute("SELECT name, photo FROM students WHERE id = ?", (id,)).fetchone()
    if row:
        conn.execute("DELETE FROM students WHERE id = ?", (id,))
        conn.commit()
        if row["photo"]:
            abs_photo = os.path.join(BASE_DIR, "static", row["photo"])
            if os.path.exists(abs_photo):
                try:
                    os.remove(abs_photo)
                except OSError:
                    pass
        flash(f"Student '{row['name']}' deleted successfully.", "success")
    else:
        flash("Student not found.", "warning")
    conn.close()
    return redirect(url_for("students"))


# -----------------------------------
# Export & Report Routes (Admin Only)
# -----------------------------------
@app.route("/export-excel")
@login_required
def export_excel():
    filters = _extract_filter_params(request.args)
    matched = get_filtered_students(filters)
    summary = _build_filter_summary(filters)
    filename = "filtered_students.xlsx" if summary else "all_students.xlsx"
    excel_io = generate_students_excel(matched, sheet_title="Students")
    return send_file(
        excel_io,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/export-pdf")
@login_required
def export_pdf():
    filters = _extract_filter_params(request.args)
    matched = get_filtered_students(filters)
    summary = _build_filter_summary(filters)
    title = "Filtered Student Records Report" if summary else "All Students Report"
    filename = "filtered_students_report.pdf" if summary else "all_students_report.pdf"
    pdf_io = generate_students_pdf(matched, report_title=title, filter_summary=summary)
    return send_file(
        pdf_io,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/export-csv")
@login_required
def export_csv():
    filters = _extract_filter_params(request.args)
    matched = get_filtered_students(filters)
    output = io.StringIO()
    writer = csv.writer(output)
    keys = [
        "id", "name", "usn", "class_name", "branch", "department",
        "semester", "section", "batch", "admission_date", "gender", "dob",
        "blood_group", "email", "phone", "address", "city", "state",
        "pincode", "academic_details", "father_name", "mother_name",
        "parent_phone", "github", "linkedin",
    ]
    writer.writerow([k.replace("_", " ").title() for k in keys])
    for s in matched:
        writer.writerow([s.get(k, "") for k in keys])
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=students.csv"},
    )


@app.route("/download-pdf/<int:id>")
@login_required
def download_pdf(id):
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM students WHERE id = ?", (id,)).fetchone()
    conn.close()
    if not row:
        flash("Student not found.", "danger")
        return redirect(url_for("students"))

    student = dict(row)
    photo_abs = None
    if student.get("photo"):
        candidate = os.path.join(BASE_DIR, "static", student["photo"])
        if os.path.exists(candidate):
            photo_abs = candidate

    verify_url = request.url_root.rstrip("/") + url_for("verify_student_qr", usn=student["usn"])
    pdf_io = generate_single_student_pdf(student, photo_abs_path=photo_abs, verify_url=verify_url)
    safe_usn = secure_filename(student["usn"]) or f"student_{id}"
    return send_file(
        pdf_io,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{safe_usn}_Report.pdf",
    )


@app.route("/download-excel/<int:id>")
@login_required
def download_excel(id):
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM students WHERE id = ?", (id,)).fetchone()
    conn.close()
    if not row:
        flash("Student not found.", "danger")
        return redirect(url_for("students"))

    student = dict(row)
    excel_io = generate_single_student_excel(student)
    safe_usn = secure_filename(student["usn"]) or f"student_{id}"
    return send_file(
        excel_io,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"{safe_usn}_Report.xlsx",
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
