from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import pbkdf2_hmac, sha256
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from typing import Callable, Iterator
from urllib.parse import urlsplit
from uuid import uuid4
import base64
import hmac
import json
import os
import re
import sqlite3
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

DATA_DIR = Path(os.getenv("DOCUMIND_DATA_DIR", str(Path(__file__).resolve().parents[1])))
AUTH_DB_PATH = DATA_DIR / "storage" / "documind.sqlite3"
SESSION_COOKIE = "documind_session"
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60
GUEST_TTL_SECONDS = 7 * 24 * 60 * 60
PASSWORD_ITERATIONS = 600_000
ALLOWED_ORIGINS = {
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
}
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")

router = APIRouter(prefix="/api/auth", tags=["auth"])
_guest_purge_handler: Callable[[set[str]], None] | None = None


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    username: str
    email: str | None
    is_guest: bool = False


class RegisterRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=254)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=254)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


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
            created_at TEXT NOT NULL,
            is_guest INTEGER NOT NULL DEFAULT 0,
            guest_expires_at INTEGER,
            username TEXT
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sessions_user_id_idx ON sessions(user_id);
        """
    )
    user_columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
    if "is_guest" not in user_columns:
        connection.execute("ALTER TABLE users ADD COLUMN is_guest INTEGER NOT NULL DEFAULT 0")
    if "guest_expires_at" not in user_columns:
        connection.execute("ALTER TABLE users ADD COLUMN guest_expires_at INTEGER")
    if "username" not in user_columns:
        connection.execute("ALTER TABLE users ADD COLUMN username TEXT")
    existing_usernames = {
        row["username"].casefold()
        for row in connection.execute("SELECT username FROM users WHERE username IS NOT NULL AND username != ''")
    }
    legacy_rows = connection.execute(
        "SELECT id, email, is_guest FROM users WHERE username IS NULL OR username = '' ORDER BY created_at, id"
    ).fetchall()
    for row in legacy_rows:
        username = _legacy_username(row["email"], row["id"], bool(row["is_guest"]))
        if username.casefold() in existing_usernames:
            suffix = re.sub(r"[^a-z0-9]", "", row["id"].casefold())[:8] or uuid4().hex[:8]
            username = f"{username[:23].rstrip('._-')}-{suffix}"
        connection.execute("UPDATE users SET username = ? WHERE id = ?", (username, row["id"]))
        existing_usernames.add(username.casefold())
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_username_idx ON users(username COLLATE NOCASE)")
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


def register_guest_purge_handler(handler: Callable[[set[str]], None]) -> None:
    global _guest_purge_handler
    _guest_purge_handler = handler


def purge_expired_guest_accounts() -> None:
    now = int(time.time())
    with _database() as connection:
        expired_ids = {
            row["id"]
            for row in connection.execute(
                "SELECT id FROM users WHERE is_guest = 1 AND guest_expires_at <= ?",
                (now,),
            )
        }
    if not expired_ids or _guest_purge_handler is None:
        return
    _guest_purge_handler(expired_ids)
    placeholders = ",".join("?" for _ in expired_ids)
    with _database() as connection:
        connection.execute(f"DELETE FROM users WHERE id IN ({placeholders}) AND is_guest = 1", tuple(expired_ids))


def _normalize_email(email: str) -> str:
    normalized = email.strip().casefold()
    if not EMAIL_PATTERN.fullmatch(normalized):
        raise _auth_error("INVALID_EMAIL", "올바른 이메일 주소를 입력하세요.", 422)
    return normalized


def _normalize_username(username: str) -> str:
    normalized = username.strip().casefold()
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise _auth_error("INVALID_USERNAME", "닉네임은 영문 소문자, 숫자, 점, 하이픈, 밑줄을 사용해 3~32자로 입력하세요.", 422)
    return normalized


def _legacy_username(email: str, user_id: str, is_guest: bool = False) -> str:
    source = f"guest-{user_id[:8]}" if is_guest else email.split("@", 1)[0]
    base = re.sub(r"[^a-z0-9._-]+", "-", source.casefold()).strip("._-") or "user"
    base = base[:32]
    return base if len(base) >= 3 else "user"


def _registration_identity(credentials: RegisterRequest, user_id: str) -> tuple[str, str]:
    if credentials.username:
        username = _normalize_username(credentials.username)
        email = _normalize_email(credentials.email) if credentials.email else f"nickname.{user_id.replace('-', '')}@accounts.invalid"
        return username, email
    if credentials.email:
        email = _normalize_email(credentials.email)
        return _normalize_username(_legacy_username(email, user_id)), email
    raise _auth_error("USERNAME_REQUIRED", "닉네임을 입력하세요.", 422)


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
    origin_host = urlsplit(origin).netloc.lower() if origin else ""
    request_host = request.headers.get("host", "").lower()
    configured_origins = {item.strip() for item in os.getenv("DOCUMIND_ALLOWED_ORIGINS", "").split(",") if item.strip()}
    if origin and origin not in ALLOWED_ORIGINS and origin not in configured_origins and origin_host != request_host:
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
        secure=request.url.scheme == "https" or os.getenv("DOCUMIND_COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        path="/",
    )


def _public_user(user_id: str, username: str, email: str | None, is_guest: bool) -> dict:
    public_email = None if is_guest or (email and email.endswith("@accounts.invalid")) else email
    return {"id": user_id, "username": username, "email": public_email, "is_guest": is_guest}


def _claim_legacy_workspaces(user_id: str) -> None:
    workspace_root = DATA_DIR / "workspaces"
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
    purge_expired_guest_accounts()
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        _check_origin(request)
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise _auth_error("AUTH_REQUIRED", "로그인이 필요합니다.", 401)
    token_hash = sha256(token.encode("utf-8")).hexdigest()
    with _database() as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        row = connection.execute(
                """SELECT users.id, users.email, users.username, users.is_guest
               FROM sessions JOIN users ON users.id = sessions.user_id
               WHERE sessions.token_hash = ? AND sessions.expires_at > ?""",
            (token_hash, int(time.time())),
        ).fetchone()
    if row is None:
        raise _auth_error("AUTH_REQUIRED", "로그인 세션이 만료되었습니다. 다시 로그인하세요.", 401)
    return AuthenticatedUser(id=row["id"], username=row["username"], email=row["email"], is_guest=bool(row["is_guest"]))


@router.post("/register", status_code=201)
def register(request: Request, response: Response, credentials: RegisterRequest) -> dict:
    purge_expired_guest_accounts()
    _check_origin(request)
    user_id = str(uuid4())
    username, email = _registration_identity(credentials, user_id)
    try:
        with _database() as connection:
            connection.execute("BEGIN IMMEDIATE")
            is_first_user = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            connection.execute(
                "INSERT INTO users(id, email, password_hash, created_at, username) VALUES (?, ?, ?, ?, ?)",
                (user_id, email, _hash_password(credentials.password), datetime.now(timezone.utc).isoformat(), username),
            )
    except sqlite3.IntegrityError as exception:
        raise _auth_error("ACCOUNT_EXISTS", "이미 사용 중인 닉네임 또는 이메일입니다.", 409) from exception
    if is_first_user:
        _claim_legacy_workspaces(user_id)
    _issue_session(user_id, request, response)
    return {"user": _public_user(user_id, username, email, False)}


@router.post("/login")
def login(request: Request, response: Response, credentials: LoginRequest) -> dict:
    purge_expired_guest_accounts()
    _check_origin(request)
    identity = credentials.username or credentials.email
    if not identity:
        raise _auth_error("USERNAME_REQUIRED", "닉네임 또는 기존 이메일을 입력하세요.", 422)
    is_email = "@" in identity
    username = None if is_email else _normalize_username(identity)
    email = _normalize_email(identity) if is_email else None
    with _database() as connection:
        if email:
            row = connection.execute(
                "SELECT id, email, username, password_hash, is_guest FROM users WHERE email = ? COLLATE NOCASE",
                (email,),
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT id, email, username, password_hash, is_guest FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
    if row is None or row["is_guest"] or not _verify_password(credentials.password, row["password_hash"]):
        raise _auth_error("INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다.", 401)
    _issue_session(row["id"], request, response)
    return {"user": _public_user(row["id"], row["username"], row["email"], False)}


@router.post("/guest", status_code=201)
def create_guest(request: Request, response: Response) -> dict:
    purge_expired_guest_accounts()
    _check_origin(request)
    user_id = str(uuid4())
    expires_at = int(time.time()) + GUEST_TTL_SECONDS
    username = f"guest-{user_id[:8]}"
    with _database() as connection:
        connection.execute(
            "INSERT INTO users(id, email, password_hash, created_at, is_guest, guest_expires_at, username) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (user_id, f"guest.{user_id}@guest.invalid", f"guest${token_urlsafe(32)}", datetime.now(timezone.utc).isoformat(), expires_at, username),
        )
    _issue_session(user_id, request, response)
    return {"user": _public_user(user_id, username, None, True), "expires_at": expires_at}


@router.post("/upgrade")
def upgrade_guest(
    credentials: RegisterRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    if not user.is_guest:
        raise _auth_error("NOT_GUEST", "게스트 계정만 이메일 계정으로 전환할 수 있습니다.", 409)
    username, email = _registration_identity(credentials, user.id)
    try:
        with _database() as connection:
            connection.execute(
                "UPDATE users SET email = ?, username = ?, password_hash = ?, is_guest = 0, guest_expires_at = NULL WHERE id = ? AND is_guest = 1",
                (email, username, _hash_password(credentials.password), user.id),
            )
    except sqlite3.IntegrityError as exception:
        raise _auth_error("ACCOUNT_EXISTS", "이미 사용 중인 닉네임 또는 이메일입니다.", 409) from exception
    return {"user": _public_user(user.id, username, email, False)}


@router.post("/change-password")
def change_password(
    request: Request,
    response: Response,
    credentials: PasswordChangeRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, str]:
    if user.is_guest:
        raise _auth_error("GUEST_ACCOUNT", "게스트 계정을 먼저 닉네임으로 전환하세요.", 409)
    with _database() as connection:
        row = connection.execute("SELECT password_hash FROM users WHERE id = ?", (user.id,)).fetchone()
        if row is None or not _verify_password(credentials.current_password, row["password_hash"]):
            raise _auth_error("INVALID_PASSWORD", "현재 비밀번호가 올바르지 않습니다.", 400)
        connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (_hash_password(credentials.new_password), user.id))
        connection.execute("DELETE FROM sessions WHERE user_id = ?", (user.id,))
    _issue_session(user.id, request, response)
    return {"status": "password_changed"}


@router.get("/me")
def current_account(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    return {"user": _public_user(user.id, user.username, user.email, user.is_guest)}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    _check_origin(request)
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with _database() as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (sha256(token.encode("utf-8")).hexdigest(),))
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return {"status": "logged_out"}