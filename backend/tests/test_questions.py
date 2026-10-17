from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main


def test_semantic_fallback_asks_model_when_keyword_search_has_no_match(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()

    upload = client.post(
        "/api/documents",
        files={"file": ("apple.txt", b"apple", "text/plain")},
    )
    assert upload.status_code == 201
    document = upload.json()
    assert document["status"] == "ready"

    captured = {}

    def select_source(question, sources):
        captured["question"] = question
        captured["sources"] = sources
        return {"answer": "파일에는 apple이라고 적혀 있습니다.", "source_ids": [sources[0]["chunk_id"]]}

    monkeypatch.setattr(main, "generate_grounded_answer", select_source)
    response = client.post("/api/questions", json={"question": "그 파일에 적힌 과일 이름은 뭐야?"})
    assert response.status_code == 200
    result = response.json()
    assert captured["sources"]
    assert result["grounded"] is True
    assert result["sources"][0]["filename"] == "apple.txt"
    assert "apple" in result["answer"].lower()


def test_model_cannot_mark_answer_grounded_without_source_ids(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    upload = client.post("/api/documents", files={"file": ("apple.txt", b"apple", "text/plain")})
    assert upload.status_code == 201

    monkeypatch.setattr(main, "generate_grounded_answer", lambda question, sources: {
        "answer": "근거가 없는 답변입니다.",
        "source_ids": [],
    })
    response = client.post("/api/questions", json={"question": "무관한 질문"})
    assert response.status_code == 200
    result = response.json()
    assert result["grounded"] is False
    assert result["sources"] == []
    assert "근거를 찾지 못했습니다" in result["answer"]


def test_document_and_question_data_are_isolated_between_accounts(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    owner, _ = test_account_factory("owner@example.test")
    other, _ = test_account_factory("other@example.test")
    upload = owner.post("/api/documents", files={"file": ("private.txt", b"private record", "text/plain")})
    assert upload.status_code == 201
    document_id = upload.json()["id"]

    assert owner.get("/api/documents").json()["total"] == 1
    assert other.get("/api/documents").json()["total"] == 0
    assert other.get(f"/api/documents/{document_id}").status_code == 404
    assert other.delete(f"/api/documents/{document_id}").status_code == 404
    question = other.post("/api/questions", json={"question": "비공개 문서 내용은?"})
    assert question.status_code == 200
    assert question.json()["sources"] == []
    assert other.get("/api/conversations").json()["total"] == 1
    assert owner.get("/api/conversations").json()["total"] == 0
