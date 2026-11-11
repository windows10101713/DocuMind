from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main


def test_small_markdown_uses_one_chunk_and_preserves_line_structure():
    markdown = "# Summary\n\n- first item\n- final item"

    chunks = main.split_text(markdown, "small-markdown")

    assert len(chunks) == 1
    assert chunks[0].content == markdown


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


def test_semantic_fallback_includes_the_last_line_of_long_markdown(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    final_line = "FINAL_LINE_SENTINEL"
    content = (" ".join(f"fillerword{index}" for index in range(4_000)) + f"\n{final_line}").encode()
    upload = client.post("/api/documents", files={"file": ("long-notes.md", content, "text/markdown")})
    assert upload.status_code == 201

    captured = {}

    def select_source(question, sources):
        captured["sources"] = sources
        source = next(source for source in sources if final_line in source["excerpt"])
        return {"answer": "마지막 줄의 내용입니다.", "source_ids": [source["chunk_id"]]}

    monkeypatch.setattr(main, "generate_grounded_answer", select_source)
    response = client.post("/api/questions", json={"question": "마크다운에서 가장 마지막 줄에는 무엇이 있나요?"})

    assert response.status_code == 200
    assert len(captured["sources"]) < len(main.DOCUMENTS[upload.json()["id"]].chunks)
    assert len(captured["sources"]) <= main.MAX_QA_CONTEXT_CHARS // main.CHUNK_SIZE_CHARS + 2
    assert final_line in response.json()["sources"][0]["excerpt"]
    assert response.json()["context_chunks"]["total"] == len(main.DOCUMENTS[upload.json()["id"]].chunks)


def test_oversized_question_scans_whole_document_and_sends_bounded_even_sample(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    final_line = "OVERSIZED_FINAL_LINE_SENTINEL"
    content = (" ".join(f"oversizedword{index}" for index in range(9_000)) + f"\n{final_line}").encode()
    upload = client.post("/api/documents", files={"file": ("large.md", content, "text/markdown")})
    assert upload.status_code == 201
    document = main.DOCUMENTS[upload.json()["id"]]
    captured = {}

    def choose_last_source(question, sources):
        captured["sources"] = sources
        source = next(item for item in sources if final_line in item["excerpt"])
        return {"answer": "마지막 내용입니다.", "source_ids": [source["chunk_id"]]}

    monkeypatch.setattr(main, "generate_grounded_answer", choose_last_source)

    response = client.post("/api/questions", json={"question": "이 파일의 마지막 줄은 무엇인가요?"})

    assert response.status_code == 200
    assert len(captured["sources"]) < len(document.chunks)
    assert len(captured["sources"]) <= main.MAX_QA_CONTEXT_CHARS // main.CHUNK_SIZE_CHARS + 2
    assert final_line in response.json()["sources"][0]["excerpt"]
    assert response.json()["context_chunks"]["total"] == len(document.chunks)


def test_keyword_match_sends_every_chunk_from_the_best_matching_document(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    final_line = "FINAL_REPORT_SENTINEL"
    decoy_upload = client.post(
        "/api/documents",
        files={"file": ("unrelated.md", b"Unrelated document without the target keyword.", "text/markdown")},
    )
    assert decoy_upload.status_code == 201
    content = (
        "# Presentation report\nThe unique keyword is opening.\n"
        + "\n".join(f"Filler line {index} with ordinary content." for index in range(900))
        + f"\n{final_line}"
    ).encode()
    upload = client.post("/api/documents", files={"file": ("report.md", content, "text/markdown")})
    assert upload.status_code == 201
    document = main.DOCUMENTS[upload.json()["id"]]
    captured = {}

    def select_last_chunk(question, sources):
        captured["sources"] = sources
        final_source = next(source for source in sources if final_line in source["excerpt"])
        return {"answer": "마지막 내용입니다.", "source_ids": [final_source["chunk_id"]]}

    monkeypatch.setattr(main, "generate_grounded_answer", select_last_chunk)
    response = client.post("/api/questions", json={"question": "opening 이 보고서에서 무엇을 의미해?"})

    assert response.status_code == 200
    assert len(captured["sources"]) <= len(document.chunks)
    assert any(final_line in source["excerpt"] for source in captured["sources"])
    assert {source["document_id"] for source in captured["sources"]} == {document.id}
    assert response.json()["sources"][0]["chunk_id"] == document.chunks[-1].id
    assert response.json()["context_chunks"]["total"] == len(document.chunks)


def test_question_is_limited_to_the_selected_document(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    first = client.post("/api/documents", files={"file": ("first.txt", b"first document evidence", "text/plain")})
    selected = client.post("/api/documents", files={"file": ("selected.txt", b"selected document evidence", "text/plain")})
    assert first.status_code == selected.status_code == 201
    captured = {}

    def select_source(question, sources):
        captured["sources"] = sources
        return {"answer": "선택한 문서의 근거입니다.", "source_ids": [sources[0]["chunk_id"]]}

    monkeypatch.setattr(main, "generate_grounded_answer", select_source)
    response = client.post("/api/questions", json={
        "question": "evidence 내용은?",
        "document_id": selected.json()["id"],
    })

    assert response.status_code == 200
    assert {source["filename"] for source in captured["sources"]} == {"selected.txt"}
    assert response.json()["sources"][0]["filename"] == "selected.txt"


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


def test_ai_failure_does_not_return_candidate_excerpts_as_the_answer(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path / "storage")
    main.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    client, _ = test_account_factory()
    upload = client.post("/api/documents", files={"file": ("code.txt", b"PROGRAM_SUMMARY_SENTINEL", "text/plain")})
    assert upload.status_code == 201

    def fail_ai(question, sources):
        raise RuntimeError("model request failed")

    monkeypatch.setattr(main, "generate_grounded_answer", fail_ai)
    response = client.post("/api/questions", json={"question": "프로그램 요약은?"})

    assert response.status_code == 200
    assert response.json()["grounded"] is False
    assert response.json()["sources"] == []
    assert "AI가 답변을 생성하지 못해 답을 보류했습니다" in response.json()["answer"]
    assert "PROGRAM_SUMMARY_SENTINEL" not in response.json()["answer"]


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
