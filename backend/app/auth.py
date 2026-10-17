from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import pbkdf2_hmac, sha256
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from typing import Iterator
from uuid import uuid4
import base64
import hmac
import json
import re
import sqlite3
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

AUTH_DB_PATH = Path(__file__).resolve().parents[1] / "storage" / "documind.sqlite3"
SESSION_COOKIE = "documind_session"
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60
PASSWORD_ITERATIONS = 600_000
ALLOWED_ORIGINS = {
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
}
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

router = APIRouter(prefix="/api/auth", tags=["auth"])


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    email: str


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    AUTH_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(AUTH_DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sessions_user_id_idx ON sessions(user_id);
        """
    )
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _auth_error(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _normalize_email(email: str) -> str:
    normalized = email.strip().casefold()
    if not EMAIL_PATTERN.fullmatch(normalized):
        raise _auth_error("INVALID_EMAIL", "올바른 이메일 주소를 입력하세요.", 422)
    return normalized


def _hash_password(password: str) -> str:
    salt = token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    salt_text = base64.urlsafe_b64encode(salt).decode("ascii").rstrip("=")
    digest_text = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt_text}${digest_text}"


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt_text, expected_text = password_hash.split("$", 3)
        iterations = int(iterations_text)
        if algorithm != "pbkdf2_sha256" or not 100_000 <= iterations <= 1_000_000:
            return False
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        expected = base64.urlsafe_b64decode(expected_text + "=" * (-len(expected_text) % 4))
    except (ValueError, TypeError):
        return False
    actual = pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        raise _auth_error("INVALID_ORIGIN", "허용되지 않은 요청 출처입니다.", 403)


def _issue_session(user_id: str, request: Request, response: Response) -> None:
    token = token_urlsafe(32)
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    with _database() as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        connection.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (sha256(token.encode("utf-8")).hexdigest(), user_id, expires_at),
        )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        path="/",
    )


def _claim_legacy_workspaces(user_id: str) -> None:
    workspace_root = Path(__file__).resolve().parents[1] / "workspaces"
    if not workspace_root.exists():
        return
    for root in workspace_root.iterdir():
        if not root.is_dir() or root.is_symlink():
            continue
        metadata_path = root / ".documind-workspace.json"
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if metadata.get("owner_id"):
            continue
        metadata["owner_id"] = user_id
        temporary = metadata_path.with_name(f".{metadata_path.name}.{uuid4().hex}.tmp")
        temporary.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        temporary.replace(metadata_path)


def get_current_user(request: Request) -> AuthenticatedUser:
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        _check_origin(request)
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise _auth_error("AUTH_REQUIRED", "로그인이 필요합니다.", 401)
    token_hash = sha256(token.encode("utf-8")).hexdigest()
    with _database() as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        row = connection.execute(
            """SELECT users.id, users.email
               FROM sessions JOIN users ON users.id = sessions.user_id
               WHERE sessions.token_hash = ? AND sessions.expires_at > ?""",
            (token_hash, int(time.time())),
        ).fetchone()
    if row is None:
        raise _auth_error("AUTH_REQUIRED", "로그인 세션이 만료되었습니다. 다시 로그인하세요.", 401)
    return AuthenticatedUser(id=row["id"], email=row["email"])


@router.post("/register", status_code=201)
def register(request: Request, response: Response, credentials: RegisterRequest) -> dict:
    _check_origin(request)
    email = _normalize_email(credentials.email)
    user_id = str(uuid4())
    try:
        with _database() as connection:
            connection.execute("BEGIN IMMEDIATE")
            is_first_user = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            connection.execute(
                "INSERT INTO users(id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (user_id, email, _hash_password(credentials.password), datetime.now(timezone.utc).isoformat()),
            )
    except sqlite3.IntegrityError as exception:
        raise _auth_error("ACCOUNT_EXISTS", "이미 사용 중인 이메일입니다.", 409) from exception
    if is_first_user:
        _claim_legacy_workspaces(user_id)
    _issue_session(user_id, request, response)
    return {"user": {"id": user_id, "email": email}}


@router.post("/login")
def login(request: Request, response: Response, credentials: LoginRequest) -> dict:
    _check_origin(request)
    email = _normalize_email(credentials.email)
    with _database() as connection:
        row = connection.execute(
            "SELECT id, email, password_hash FROM users WHERE email = ? COLLATE NOCASE",
            (email,),
        ).fetchone()
    if row is None or not _verify_password(credentials.password, row["password_hash"]):
        raise _auth_error("INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다.", 401)
    _issue_session(row["id"], request, response)
    return {"user": {"id": row["id"], "email": row["email"]}}


@router.get("/me")
def current_account(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return {"user": {"id": user.id, "email": user.email}}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    _check_origin(request)
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with _database() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (sha256(token.encode("utf-8")).hexdigest(),))
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return {"status": "logged_out"}