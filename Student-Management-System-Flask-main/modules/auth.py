from functools import wraps
from flask import session, redirect, url_for, flash, request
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
    """Protect admin routes and redirect unauthenticated users to /login."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Please log in as an administrator to access this page.", "warning")
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)
    return wrapped_view
