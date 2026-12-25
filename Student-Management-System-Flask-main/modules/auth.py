from functools import wraps
from flask import session, redirect, url_for, flash, request, jsonify
from werkzeug.security import check_password_hash
from modules.db import get_db_connection


def authenticate_admin(username: str, password: str):
    """Verify admin credentials against hashed password in SQLite."""
    if not username or not password:
        return None
    conn = get_db_connection()
    admin = conn.execute(
        "SELECT id, username, password_hash, full_name FROM admins WHERE username = ?",
        (username.strip(),),
    ).fetchone()
    conn.close()
    if admin and check_password_hash(admin["password_hash"], password):
        return {
            "id": admin["id"],
            "username": admin["username"],
            "full_name": admin["full_name"],
        }
    return None


def login_required(view_func):
    """Protect admin routes and APIs; return 401 JSON for /api/* or redirect to /login."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not session.get("admin_id"):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Admin login required."}), 401
            flash("Please log in as an administrator to access this page.", "warning")
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped_view


def authenticate_student(usn: str, secret: str):
    """
    Verify student credentials using Enrollment No.
    Accepts Enrollment No itself as password (or Date of Birth / Mobile Number).
    """
    if not usn or not secret:
        return None
    clean_usn = usn.strip().upper()
    clean_secret = secret.strip()
    conn = get_db_connection()
    student = conn.execute(
        "SELECT id, name, usn, dob, phone FROM students WHERE UPPER(usn) = ?",
        (clean_usn,),
    ).fetchone()
    conn.close()
    if student and (
        clean_secret.upper() == clean_usn
        or (student["dob"] and student["dob"].strip() == clean_secret)
        or (student["phone"] and student["phone"].strip() == clean_secret)
    ):
        return {
            "id": student["id"],
            "name": student["name"],
            "usn": student["usn"],
        }
    return None


def student_login_required(view_func):
    """Protect student self-service routes so students can only view their own profile."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not session.get("student_id"):
            flash("Please log in with your Roll Number and Date of Birth.", "warning")
            return redirect(url_for("student_login"))
        return view_func(*args, **kwargs)
    return wrapped_view
