import sqlite3

from fastapi.testclient import TestClient

import app.auth as auth
import app.main as main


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


def test_data_apis_require_an_authenticated_session(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "accounts.sqlite3")
    client = TestClient(main.app)

    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/workspaces").status_code == 401
    assert client.post("/api/questions", json={"question": "질문"}).status_code == 401