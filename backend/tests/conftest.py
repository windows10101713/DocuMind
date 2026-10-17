from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import app.auth as auth
import app.main as main
import app.workspaces as workspaces


@pytest.fixture
def test_account_factory(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "AUTH_DB_PATH", tmp_path / "accounts.sqlite3")
    monkeypatch.setattr(auth, "_claim_legacy_workspaces", lambda user_id: None)
    main.DOCUMENTS.clear()
    main.CONVERSATIONS.clear()
    main.DOCUMENT_CHANGESETS.clear()
    workspaces.CHANGESETS.clear()

    def create_account(email: str | None = None):
        client = TestClient(main.app)
        account_email = email or f"{uuid4().hex}@example.test"
        response = client.post(
            "/api/auth/register",
            json={"email": account_email, "password": "Test-passphrase-42!"},
        )
        assert response.status_code == 201
        return client, response.json()["user"]

    return create_account