"""Investigator login: PBKDF2 password hashes and opaque session tokens."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time

from fastapi import Depends, Header, HTTPException, Query

from . import db

DEFAULT_USER = "investigator"
PASSWORD_ENV = "FX_ADMIN_PASSWORD"   # password of the first account, only read when there are no users yet


def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def ensure_default_user() -> None:
    """Creates the first account. Without FX_ADMIN_PASSWORD it gets a random password, shown once in the server window."""
    if db.scalar("SELECT COUNT(*) FROM users") == 0:
        given = os.environ.get(PASSWORD_ENV, "")
        if given and len(given) < 8:
            raise SystemExit(f"{PASSWORD_ENV} must be at least 8 characters")
        password = given or secrets.token_urlsafe(12)
        salt = secrets.token_hex(16)
        with db.tx() as c:
            c.execute("INSERT INTO users(username, full_name, password_hash, salt, created_at) VALUES(?,?,?,?,?)",
                      (DEFAULT_USER, "Lead Investigator", _hash(password, salt), salt, time.time()))
        if not given:
            print(f"\n  First start. Sign in with\n    username: {DEFAULT_USER}\n    password: {password}\n"
                  "  This password is shown only once. Change it under Settings.\n", flush=True)


def login(username: str, password: str) -> tuple[str, dict]:
    u = db.row("SELECT * FROM users WHERE username=?", (username,))
    if not u or not hmac.compare_digest(u["password_hash"], _hash(password, u["salt"])):
        raise HTTPException(401, "Invalid username or password")
    if not u.get("active", 1):
        raise HTTPException(403, "This account has been deactivated")
    token = secrets.token_urlsafe(32)
    with db.tx() as c:
        c.execute("INSERT INTO sessions(token, user_id, created_at) VALUES(?,?,?)", (token, u["id"], time.time()))
    db.audit(username, "login")
    return token, {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u.get("role") or "admin"}


def change_password(user: dict, current: str, new: str) -> None:
    u = db.row("SELECT * FROM users WHERE id=?", (user["id"],))
    if not hmac.compare_digest(u["password_hash"], _hash(current, u["salt"])):
        raise HTTPException(400, "Current password is incorrect")
    if len(new) < 8:
        raise HTTPException(400, "New password must be at least 8 characters")
    salt = secrets.token_hex(16)
    with db.tx() as c:
        c.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?", (_hash(new, salt), salt, u["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
    db.audit(u["username"], "password_changed")


def logout(token: str) -> None:
    with db.tx() as c:
        c.execute("DELETE FROM sessions WHERE token=?", (token,))


def _user_for(token: str | None) -> dict:
    if not token:
        raise HTTPException(401, "Not authenticated")
    u = db.row("""SELECT u.id, u.username, u.full_name, COALESCE(u.role,'admin') role, COALESCE(u.active,1) active
                  FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?""", (token,))
    if not u or not u["active"]:
        raise HTTPException(401, "Session expired")
    return u


def current_user(authorization: str | None = Header(default=None), token: str | None = Query(default=None)) -> dict:
    """Bearer header for API calls; ?token= for file downloads opened as links."""
    t = token
    if authorization and authorization.lower().startswith("bearer "):
        t = authorization[7:]
    return _user_for(t)


ROLES = ("admin", "investigator", "viewer")


def writer(user: dict = Depends(current_user)) -> dict:
    """Investigators and admins may change evidence and run jobs; viewers may only read."""
    if user["role"] == "viewer":
        raise HTTPException(403, "Your role (viewer) is read-only")
    return user


def admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Only an administrator can do this")
    return user


def list_users() -> list[dict]:
    return db.rows("SELECT id, username, full_name, COALESCE(role,'admin') role, COALESCE(active,1) active, created_at FROM users ORDER BY id")


def create_user(username: str, full_name: str, role: str, password: str) -> dict:
    username = username.strip().lower()
    if not username or len(password) < 8 or role not in ROLES:
        raise HTTPException(400, "Username, a role and a password of at least 8 characters are required")
    if db.row("SELECT id FROM users WHERE username=?", (username,)):
        raise HTTPException(400, "That username already exists")
    salt = secrets.token_hex(16)
    with db.tx() as c:
        c.execute("INSERT INTO users(username, full_name, password_hash, salt, created_at, role, active) VALUES(?,?,?,?,?,?,1)",
                  (username, full_name or username, _hash(password, salt), salt, time.time(), role))
    return db.row("SELECT id, username, full_name, role, active FROM users WHERE username=?", (username,))


def update_user(user_id: int, me: dict, role: str | None, active: bool | None) -> None:
    if user_id == me["id"] and (role not in (None, "admin") or active is False):
        raise HTTPException(400, "You cannot demote or deactivate your own account")
    with db.tx() as c:
        if role is not None:
            if role not in ROLES:
                raise HTTPException(400, "Unknown role")
            c.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
        if active is not None:
            c.execute("UPDATE users SET active=? WHERE id=?", (int(active), user_id))
            if not active:
                c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
