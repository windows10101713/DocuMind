import json
import sqlite3
import time
from uuid import uuid4

from fastapi.testclient import TestClient

import app.auth as auth
import app.main as main
import app.workspaces as workspaces


def test_register_login_me_logout_and_password_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "accounts.sqlite3")
    monkeypatch.setattr(auth, "_claim_legacy_workspaces", lambda user_id: None)
    client = TestClient(main.app)

    registered = client.post(
        "/api/auth/register",
        json={"email": "First.User@example.com", "password": "correct-horse-42"},
    )
    assert registered.status_code == 201
    user = registered.json()["user"]
    assert user["email"] == "first.user@example.com"
    cookie = registered.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"] == user

    with sqlite3.connect(auth.AUTH_DB_PATH) as connection:
        stored_hash = connection.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()[0]
    assert stored_hash != "correct-horse-42"
    assert stored_hash.startswith("pbkdf2_sha256$")

    duplicate = client.post(
        "/api/auth/register",
        json={"email": "FIRST.USER@example.com", "password": "correct-horse-42"},
    )
    assert duplicate.status_code == 409

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"email": "first.user@example.com", "password": "wrong-password"},
    )
    assert login.status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"email": "FIRST.USER@example.com", "password": "correct-horse-42"},
    )
    assert login.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_registration_rejects_weak_password_and_untrusted_origin(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "accounts.sqlite3")
    monkeypatch.setattr(auth, "_claim_legacy_workspaces", lambda user_id: None)
    client = TestClient(main.app)

    weak_password = client.post(
        "/api/auth/register",
        json={"email": "user@example.com", "password": "short"},
    )
    assert weak_password.status_code == 422

    untrusted_origin = client.post(
        "/api/auth/register",
        headers={"Origin": "https://attacker.example"},
        json={"email": "user@example.com", "password": "correct-horse-42"},
    )
    assert untrusted_origin.status_code == 403


def test_existing_user_database_migrates_without_losing_accounts(monkeypatch, tmp_path):
    database_path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL COLLATE NOCASE UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO users(id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            ("existing-user", "existing@example.com", "stored-hash", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO users(id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            ("existing-user-2", "existing@another.test", "stored-hash", "2026-01-02T00:00:00Z"),
        )
    monkeypatch.setattr(auth, "AUTH_DB_PATH", database_path)

    with auth._database() as connection:
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
        users = connection.execute("SELECT id, is_guest, guest_expires_at, username FROM users ORDER BY id").fetchall()

    assert {"is_guest", "guest_expires_at"}.issubset(columns)
    assert "username" in columns
    assert tuple(users[0]) == ("existing-user", 0, None, "existing")
    assert users[1][3].startswith("existing-")
    assert len({row[3] for row in users}) == 2


def test_data_apis_require_an_authenticated_session(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "accounts.sqlite3")
    client = TestClient(main.app)

    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/workspaces").status_code == 401
    assert client.post("/api/questions", json={"question": "질문"}).status_code == 401


def test_capabilities_and_source_file_upload(test_account_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    anonymous_client = TestClient(main.app)
    assert anonymous_client.get("/api/capabilities").status_code == 200
    client, _ = test_account_factory()

    capabilities = client.get("/api/capabilities")
    assert capabilities.status_code == 200
    assert ".ipynb" in capabilities.json()["document_extensions"]
    assert ".py" in capabilities.json()["document_extensions"]
    assert capabilities.json()["max_document_size_bytes"] == 50 * 1024 * 1024
    assert capabilities.json()["max_document_edit_bytes"] == 1024 * 1024
    error_codes = {item["code"] for item in capabilities.json()["help_errors"]}
    assert {"ACTIVE_CONTENT_NOT_ALLOWED", "WORKSPACE_CHANGED", "AZURE_OPENAI_UNAVAILABLE"} <= error_codes
    help_errors = capabilities.json()["help_errors"]
    safety_limits = capabilities.json()["safety_limits"]
    assert len(help_errors) >= 60
    assert all(item["category"] and item["meaning"] and item["action"] for item in help_errors)
    assert any("ZIP" in item["category"] for item in safety_limits)
    assert len(safety_limits) >= 10

    response = client.post(
        "/api/documents",
        files={"file": ("analysis.py", b"print('DocuMind')", "text/x-python")},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "ready"


def test_document_mime_allowlist_matches_text_format():
    assert main.allowed_document_mime_type(".py", "text/x-python")
    assert main.allowed_document_mime_type(".ipynb", "application/x-ipynb+json")
    assert not main.allowed_document_mime_type(".py", "application/pdf")
    assert not main.allowed_document_mime_type(".txt", "application/javascript")


def test_guest_upgrade_preserves_account_identity(test_account_factory, monkeypatch):
    client = TestClient(main.app)
    response = client.post("/api/auth/guest")
    assert response.status_code == 201
    guest = response.json()["user"]
    assert guest["email"] is None
    assert guest["is_guest"] is True

    upgraded = client.post(
        "/api/auth/upgrade",
        json={"username": "guest-upgrade", "password": "correct-horse-42"},
    )
    assert upgraded.status_code == 200
    assert upgraded.json()["user"] == {
        "id": guest["id"],
        "username": "guest-upgrade",
        "email": None,
        "is_guest": False,
    }
    assert client.get("/api/auth/me").json()["user"]["id"] == guest["id"]
    assert client.post("/api/auth/logout").status_code == 200
    assert client.post(
        "/api/auth/login",
        json={"username": "guest-upgrade", "password": "correct-horse-42"},
    ).status_code == 200


def test_nickname_registration_and_login_do_not_require_email(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "accounts.sqlite3")
    monkeypatch.setattr(auth, "_claim_legacy_workspaces", lambda user_id: None)
    client = TestClient(main.app)

    registered = client.post(
        "/api/auth/register",
        json={"username": "Aurora.Student", "password": "correct-horse-42"},
    )
    assert registered.status_code == 201
    user = registered.json()["user"]
    assert user["username"] == "aurora.student"
    assert user["email"] is None
    assert user["is_guest"] is False

    with auth._database() as connection:
        stored_email = connection.execute("SELECT email FROM users WHERE id = ?", (user["id"],)).fetchone()[0]
    assert stored_email.endswith("@accounts.invalid")

    assert client.post("/api/auth/logout").status_code == 200
    assert client.post(
        "/api/auth/login",
        json={"username": "aurora.student", "password": "correct-horse-42"},
    ).status_code == 200
    duplicate = client.post(
        "/api/auth/register",
        json={"username": "AURORA.STUDENT", "password": "another-correct-42"},
    )
    assert duplicate.status_code == 409


def test_password_reset_email_routes_are_not_exposed():
    client = TestClient(main.app)

    assert client.get("/api/auth/recovery-status").status_code == 404
    assert client.post("/api/auth/password-reset/request", json={"email": "user@example.com"}).status_code in {404, 405}
    assert client.post(
        "/api/auth/password-reset/confirm",
        json={"token": "opaque-reset-token-value", "new_password": "correct-horse-42"},
    ).status_code in {404, 405}


def test_password_change_remains_available_and_revokes_other_sessions(test_account_factory):
    client, user = test_account_factory()
    another_session = TestClient(main.app)
    logged_in = another_session.post(
        "/api/auth/login",
        json={"email": user["email"], "password": "Test-passphrase-42!"},
    )
    assert logged_in.status_code == 200

    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": "Test-passphrase-42!", "new_password": "new-correct-horse-42"},
    )
    assert changed.status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert another_session.get("/api/auth/me").status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": user["email"], "password": "Test-passphrase-42!"},
    ).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": user["email"], "password": "new-correct-horse-42"},
    ).status_code == 200


def test_expired_guest_data_and_workspaces_are_removed(test_account_factory, monkeypatch, tmp_path):
    storage_root = tmp_path / "storage"
    workspace_root = tmp_path / "workspaces"
    workspace_root.mkdir()
    monkeypatch.setattr(main, "STORAGE_DIR", storage_root)
    monkeypatch.setattr(workspaces, "WORKSPACE_ROOT", workspace_root)
    client = TestClient(main.app)
    guest = client.post("/api/auth/guest").json()["user"]

    document_id = str(uuid4())
    document_root = storage_root / guest["id"] / document_id
    document_root.mkdir(parents=True)
    document_path = document_root / "original.txt"
    document_path.write_text("guest content", encoding="utf-8")
    main.DOCUMENTS[document_id] = main.DocumentRecord(
        id=document_id,
        user_id=guest["id"],
        filename="note.txt",
        file_type="txt",
        file_size=13,
        sha256="guest-test",
        storage_path=str(document_path),
    )
    main.save_app_state()
    workspace_id, created_workspace = workspaces._create_workspace("Guest files", guest["id"])

    with auth._database() as connection:
        connection.execute(
            "UPDATE users SET guest_expires_at = ? WHERE id = ?",
            (int(time.time()) - 1, guest["id"]),
        )

    assert client.get("/api/auth/me").status_code == 401
    assert guest["id"] not in {row[0] for row in sqlite3.connect(auth.AUTH_DB_PATH).execute("SELECT id FROM users")}
    assert not document_root.exists()
    assert not created_workspace.exists()
    assert document_id not in main.DOCUMENTS
    assert json.loads((storage_root / "documind-state.json").read_text(encoding="utf-8"))["documents"] == []