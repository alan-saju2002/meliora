import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, Tuple
from aiohttp import web
from .database import get_db_connection

SESSION_DURATION_DAYS = 7

def hash_password(password: str) -> str:
    """Hashes password using PBKDF2-HMAC-SHA256 with a unique random salt."""
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000)
    return f"{salt}:{key.hex()}"

def verify_password(stored_hash: str, password: str) -> bool:
    """Verifies a password against the stored salt:hash."""
    try:
        salt, key_hex = stored_hash.split(":")
        check_key = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000)
        return secrets.compare_digest(check_key.hex(), key_hex)
    except Exception:
        return False

def create_session(user_type: str, user_id: int, identifier: str) -> str:
    """Creates a persistent session token in the database."""
    token = secrets.token_urlsafe(36)
    expires_at = datetime.utcnow() + timedelta(days=SESSION_DURATION_DAYS)
    
    conn = get_db_connection()
    with conn:
        conn.execute("""
            INSERT INTO user_sessions (token, user_type, user_id, identifier, expires_at)
            VALUES (?, ?, ?, ?, ?);
        """, (token, user_type, user_id, identifier, expires_at.isoformat()))
    conn.close()
    return token

def get_session(token: str) -> Optional[Dict[str, Any]]:
    """Retrieves and validates an active session."""
    if not token:
        return None
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT token, user_type, user_id, identifier, expires_at 
        FROM user_sessions 
        WHERE token = ?;
    """, (token,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        return None
    
    # Check expiration
    expires_at = datetime.fromisoformat(row["expires_at"])
    if datetime.utcnow() > expires_at:
        delete_session(token)
        return None
    
    return dict(row)

def delete_session(token: str):
    """Invalidates/deletes a session token."""
    conn = get_db_connection()
    with conn:
        conn.execute("DELETE FROM user_sessions WHERE token = ?;", (token,))
    conn.close()

def extract_token_from_request(request: web.Request) -> Optional[str]:
    """Extracts bearer token or cookie from request."""
    # Check Authorization header: Bearer <token>
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    
    # Check cookies
    cookie_token = request.cookies.get("meliora_session")
    if cookie_token:
        return cookie_token.strip()
    
    # Check query param (useful for direct downloads/exports)
    return request.query.get("token")

async def get_authenticated_user(request: web.Request) -> Optional[Dict[str, Any]]:
    """Returns the authenticated user dict or None."""
    token = extract_token_from_request(request)
    if not token:
        return None
    return get_session(token)

async def require_student(request: web.Request) -> Dict[str, Any]:
    """Validates student session and returns student profile. Raises 401 if unauthorized."""
    session = await get_authenticated_user(request)
    if not session or session["user_type"] != "student":
        raise web.HTTPUnauthorized(
            text='{"error": "Unauthorized student access. Please log in with your Registration Number."}',
            content_type="application/json"
        )
    
    # Fetch full student record
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT s.*, c.name as college_name, c.code as college_code, c.city as college_city
        FROM students s
        JOIN colleges c ON s.college_id = c.id
        WHERE s.id = ? AND s.status != 'deleted';
    """, (session["user_id"],))
    student = cursor.fetchone()
    conn.close()
    
    if not student:
        raise web.HTTPUnauthorized(
            text='{"error": "Student account is no longer active or has been deleted."}',
            content_type="application/json"
        )
    
    data = dict(student)
    data["session_token"] = session["token"]
    return data

async def require_admin(request: web.Request) -> Dict[str, Any]:
    """Validates admin session (or master as admin) and returns admin user."""
    session = await get_authenticated_user(request)
    if not session or session["user_type"] not in ("admin", "master"):
        raise web.HTTPUnauthorized(
            text='{"error": "Admin credentials required. Access denied."}',
            content_type="application/json"
        )
    
    conn = get_db_connection()
    cursor = conn.cursor()
    if session["user_type"] == "admin":
        cursor.execute("""
            SELECT a.id, a.username, a.full_name, a.role, a.is_active,
                   a.college_id, c.name as college_name, c.code as college_code, c.city as college_city
            FROM admin_users a
            LEFT JOIN colleges c ON a.college_id = c.id
            WHERE a.id = ?;
        """, (session["user_id"],))
    else:
        cursor.execute("SELECT id, username, full_name, role, is_active FROM master_users WHERE id = ?;", (session["user_id"],))
    user = cursor.fetchone()
    conn.close()
    
    if not user or not user["is_active"]:
        raise web.HTTPUnauthorized(
            text='{"error": "Account is inactive or disabled."}',
            content_type="application/json"
        )
    
    data = dict(user)
    if session["user_type"] == "admin":
        if data.get("role") == "volunteer":
            raise web.HTTPForbidden(
                text='{"error": "Volunteer accounts must use the Volunteer Desk (/volunteer)."}',
                content_type="application/json"
            )
        if not data.get("college_id"):
            raise web.HTTPForbidden(
                text='{"error": "No college is assigned to this College Portal account. Please contact Master Administrator."}',
                content_type="application/json"
            )
    data["session_token"] = session["token"]
    data["user_type"] = session["user_type"]
    return data

async def require_volunteer(request: web.Request) -> Dict[str, Any]:
    """Validates volunteer (or master) session and returns user dict."""
    session = await get_authenticated_user(request)
    if not session or session["user_type"] not in ("admin", "master"):
        raise web.HTTPUnauthorized(
            text='{"error": "Volunteer credentials required. Please sign in."}',
            content_type="application/json"
        )

    conn = get_db_connection()
    cursor = conn.cursor()
    if session["user_type"] == "admin":
        cursor.execute(
            "SELECT id, username, full_name, role, is_active, college_id FROM admin_users WHERE id = ?;",
            (session["user_id"],),
        )
    else:
        cursor.execute(
            "SELECT id, username, full_name, role, is_active FROM master_users WHERE id = ?;",
            (session["user_id"],),
        )
    user = cursor.fetchone()
    conn.close()

    if not user or not user["is_active"]:
        raise web.HTTPUnauthorized(
            text='{"error": "Account is inactive or disabled."}',
            content_type="application/json"
        )

    data = dict(user)
    if session["user_type"] == "admin" and data.get("role") != "volunteer":
        raise web.HTTPForbidden(
            text='{"error": "Volunteer privileges required. College Portal accounts cannot access the Volunteer Desk."}',
            content_type="application/json"
        )
    data["session_token"] = session["token"]
    data["user_type"] = "volunteer" if session["user_type"] == "admin" else "master"
    return data

async def require_master(request: web.Request) -> Dict[str, Any]:
    """Validates master session and returns master user."""
    session = await get_authenticated_user(request)
    if not session or session["user_type"] != "master":
        raise web.HTTPForbidden(
            text='{"error": "Master privilege required. Access denied."}',
            content_type="application/json"
        )
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, username, full_name, role, is_active FROM master_users WHERE id = ?;", (session["user_id"],))
    user = cursor.fetchone()
    conn.close()
    
    if not user or not user["is_active"]:
        raise web.HTTPForbidden(
            text='{"error": "Master account is inactive or disabled."}',
            content_type="application/json"
        )
    
    data = dict(user)
    data["session_token"] = session["token"]
    return data

