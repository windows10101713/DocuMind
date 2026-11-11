from pathlib import Path

import app.main as main


def test_documents_and_conversations_restore_after_process_state_reset(monkeypatch, tmp_path):
    storage = tmp_path / "persistent-storage"
    monkeypatch.setattr(main, "STORAGE_DIR", storage)
    main.DOCUMENTS.clear()
    main.CONVERSATIONS.clear()

    document_id = "doc-restore-test"
    document_directory = storage / "test-user" / document_id
    document_directory.mkdir(parents=True)
    original_path = document_directory / "original.txt"
    original_path.write_text("persistent document content", encoding="utf-8")
    document = main.DocumentRecord(
        id=document_id,
        user_id="test-user",
        filename="original.txt",
        file_type="txt",
        file_size=26,
        sha256="state-test-hash",
        storage_path=str(original_path),
        status="ready",
        extracted_text="persistent document content",
        chunks=[main.Chunk(id=f"{document_id}-0", content="persistent document content")],
    )
    conversation = main.ConversationRecord(
        id="conversation-restore-test",
        user_id="test-user",
        question="What persists?",
        answer="The document persists.",
        sources=[{"filename": "original.txt"}],
    )
    main.DOCUMENTS[document.id] = document
    main.CONVERSATIONS[conversation.id] = conversation
    main.save_app_state()

    main.DOCUMENTS.clear()
    main.CONVERSATIONS.clear()
    main.load_app_state()

    restored_document = main.DOCUMENTS[document_id]
    assert restored_document.chunks[0].content == "persistent document content"
    assert restored_document.user_id == "test-user"
    assert main.CONVERSATIONS[conversation.id].answer == "The document persists."
    assert (storage / "documind-state.json").is_file()


def test_delete_document_removes_original_and_persisted_record(test_account_factory, monkeypatch, tmp_path):
    storage = tmp_path / "delete-storage"
    monkeypatch.setattr(main, "STORAGE_DIR", storage)
    client, user = test_account_factory()
    uploaded = client.post(
        "/api/documents",
        files={"file": ("wrong-upload.txt", b"temporary test document", "text/plain")},
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()["id"]
    document = main.DOCUMENTS[document_id]
    original_path = Path(document.storage_path)
    assert original_path.is_file()

    deleted = client.delete(f"/api/documents/{document_id}")

    assert deleted.status_code == 200
    assert deleted.json() == {"id": document_id, "status": "deleted"}
    assert not original_path.exists()
    assert document_id not in main.DOCUMENTS
    state = __import__("json").loads((storage / "documind-state.json").read_text(encoding="utf-8"))
    assert all(item["id"] != document_id for item in state["documents"])


def test_duplicate_upload_reuses_existing_document_without_error(test_account_factory, monkeypatch, tmp_path):
    storage = tmp_path / "duplicate-storage"
    monkeypatch.setattr(main, "STORAGE_DIR", storage)
    client, _ = test_account_factory()
    content = b"same document content"

    first_upload = client.post("/api/documents", files={"file": ("first.txt", content, "text/plain")})
    duplicate_upload = client.post("/api/documents", files={"file": ("renamed.txt", content, "text/plain")})

    assert first_upload.status_code == 201
    assert duplicate_upload.status_code == 200
    assert duplicate_upload.json()["already_uploaded"] is True
    assert duplicate_upload.json()["id"] == first_upload.json()["id"]
    assert duplicate_upload.json()["filename"] == "first.txt"
    assert client.get("/api/documents").json()["total"] == 1
    assert len(list(storage.glob("*/*/original.txt"))) == 1