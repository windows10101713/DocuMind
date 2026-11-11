from io import BytesIO
from pathlib import Path

from docx import Document as WordDocument
import app.main as main


def make_client(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    return client


def mock_write_plan(monkeypatch, content):
    def generate_plan(prompt, files):
        assert len(files) == 1
        return {
            "answer": "수정안을 만들었습니다.",
            "operations": [{
                "operation": "write",
                "path": files[0]["path"],
                "content": content,
                "reason": "요청한 내용을 반영했습니다.",
            }],
        }

    monkeypatch.setattr(main, "generate_workspace_plan", generate_plan)


def test_text_document_edit_requires_approval_and_updates_index(monkeypatch, tmp_path, test_account_factory):
    client = make_client(monkeypatch, tmp_path, test_account_factory)
    upload = client.post("/api/documents", files={"file": ("notes.txt", b"apple", "text/plain")})
    assert upload.status_code == 201
    document = upload.json()
    mock_write_plan(monkeypatch, "apple\nbanana")

    proposal = client.post(
        f"/api/documents/{document['id']}/assistant",
        json={"prompt": "banana도 추가해줘"},
    )
    assert proposal.status_code == 200
    payload = proposal.json()
    assert payload["mode"] == "replace"
    operation = payload["operations"][0]
    assert operation["source_filename"] == "notes.txt"
    assert operation["source_sha256"] == document["sha256"]
    assert operation["source_size"] == len(b"apple")
    assert operation["target_size"] == len(b"apple\nbanana")
    assert Path(main.DOCUMENTS[document["id"]].storage_path).read_bytes() == b"apple"

    rejected = client.post(
        f"/api/documents/{document['id']}/changes/{payload['id']}/apply",
        json={"confirm": False},
    )
    assert rejected.status_code == 400
    assert Path(main.DOCUMENTS[document["id"]].storage_path).read_bytes() == b"apple"

    applied = client.post(
        f"/api/documents/{document['id']}/changes/{payload['id']}/apply",
        json={"confirm": True},
    )
    assert applied.status_code == 200
    assert applied.json()["document"]["id"] == document["id"]
    assert Path(main.DOCUMENTS[document["id"]].storage_path).read_bytes() == b"apple\nbanana"
    assert "banana" in main.DOCUMENTS[document["id"]].extracted_text
    downloaded = client.get(f"/api/documents/{document['id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == b"apple\nbanana"
    assert downloaded.headers["content-disposition"].endswith('filename="notes.txt"')


def test_stale_document_edit_is_rejected(monkeypatch, tmp_path, test_account_factory):
    client = make_client(monkeypatch, tmp_path, test_account_factory)
    upload = client.post("/api/documents", files={"file": ("notes.txt", b"before", "text/plain")})
    document = upload.json()
    mock_write_plan(monkeypatch, "after")
    proposal = client.post(
        f"/api/documents/{document['id']}/assistant",
        json={"prompt": "바꿔줘"},
    ).json()
    source_path = Path(main.DOCUMENTS[document["id"]].storage_path)
    source_path.write_bytes(b"external change")

    applied = client.post(
        f"/api/documents/{document['id']}/changes/{proposal['id']}/apply",
        json={"confirm": True},
    )
    assert applied.status_code == 409
    assert source_path.read_bytes() == b"external change"


def test_large_document_source_uses_exact_patch_without_truncating_tail(monkeypatch, tmp_path, test_account_factory):
    client = make_client(monkeypatch, tmp_path, test_account_factory)
    filler = "\n".join(f"int filler_{index} = {index};" for index in range(30_000))
    original = f"// retained source\n{filler}\nVALUE_TO_CHANGE = 1;\nTAIL_SENTINEL"
    upload = client.post("/api/documents", files={"file": ("firmware.txt", original.encode(), "text/plain")})
    assert upload.status_code == 201
    document = upload.json()
    expected = original.replace("VALUE_TO_CHANGE = 1;", "VALUE_TO_CHANGE = 2;")
    captured = {}

    def generate_plan(prompt, files):
        captured["content"] = files[0]["content"]
        return {"answer": "고유 구간만 수정합니다.", "operations": [{
            "operation": "patch",
            "path": "source.txt",
            "patches": [{"find": "VALUE_TO_CHANGE = 1;", "replacement": "VALUE_TO_CHANGE = 2;"}],
            "reason": "요청한 상수만 변경합니다.",
        }]}

    monkeypatch.setattr(main, "generate_workspace_plan", generate_plan)
    proposal = client.post(
        f"/api/documents/{document['id']}/assistant",
        json={"prompt": "VALUE_TO_CHANGE 값을 2로 바꿔줘"},
    )

    assert proposal.status_code == 200
    operation = proposal.json()["operations"][0]
    assert len(captured["content"]) == len(original)
    assert operation["target_size"] == len(expected.encode("utf-8"))
    assert operation["content"] == expected
    assert Path(main.DOCUMENTS[document["id"]].storage_path).read_text(encoding="utf-8") == original

    applied = client.post(
        f"/api/documents/{document['id']}/changes/{proposal.json()['id']}/apply",
        json={"confirm": True},
    )

    assert applied.status_code == 200
    assert Path(main.DOCUMENTS[document["id"]].storage_path).read_text(encoding="utf-8") == expected


def test_office_document_edit_creates_markdown_copy(monkeypatch, tmp_path, test_account_factory):
    client = make_client(monkeypatch, tmp_path, test_account_factory)
    buffer = BytesIO()
    source = WordDocument()
    source.add_paragraph("Original report")
    source.save(buffer)
    original_bytes = buffer.getvalue()
    upload = client.post(
        "/api/documents",
        files={
            "file": (
                "report.docx",
                original_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert upload.status_code == 201
    document = upload.json()
    mock_write_plan(monkeypatch, "# Revised report\n\nUpdated content")

    proposal = client.post(
        f"/api/documents/{document['id']}/assistant",
        json={"prompt": "보고서를 고쳐줘"},
    )
    assert proposal.status_code == 200
    payload = proposal.json()
    assert payload["mode"] == "create_copy"
    assert payload["operations"][0]["path"].endswith(".md")

    applied = client.post(
        f"/api/documents/{document['id']}/changes/{payload['id']}/apply",
        json={"confirm": True},
    )
    assert applied.status_code == 200
    revised = applied.json()["document"]
    assert revised["id"] != document["id"]
    assert revised["filename"].endswith(".md")
    assert Path(main.DOCUMENTS[document["id"]].storage_path).read_bytes() == original_bytes
    assert Path(main.DOCUMENTS[revised["id"]].storage_path).read_text(encoding="utf-8") == "# Revised report\n\nUpdated content"