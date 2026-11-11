import json
from types import SimpleNamespace

import app.ai as ai


class FakeCompletions:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        result = next(self.responses)
        message = SimpleNamespace(content=json.dumps(result))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def setup_fake_client(monkeypatch, responses):
    completions = FakeCompletions(responses)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    monkeypatch.setattr(ai, "_build_client", lambda: (client, "test-model"))
    return completions


def test_grounded_answer_runs_independent_verification(monkeypatch):
    completions = setup_fake_client(monkeypatch, [
        {"answer": "마지막 내용은 결론입니다.", "source_ids": ["doc-2"]},
        {"supported": True, "source_ids": ["doc-2"], "reason": "인용 구절이 답을 직접 뒷받침합니다."},
    ])
    sources = [{"chunk_id": "doc-2", "filename": "notes.md", "excerpt": "마지막 내용은 결론입니다."}]

    result = ai.generate_grounded_answer("마지막 줄은?", sources)

    assert result == {"answer": "마지막 내용은 결론입니다.", "source_ids": ["doc-2"]}
    assert len(completions.calls) == 2
    assert "independent evidence verifier" in completions.calls[1]["messages"][0]["content"]


def test_rejected_answer_gets_one_repair_pass_over_all_sources(monkeypatch):
    completions = setup_fake_client(monkeypatch, [
        {"answer": "첫 청크가 마지막 줄입니다.", "source_ids": ["doc-0"]},
        {"supported": False, "source_ids": [], "reason": "인용된 일부 청크로 문서의 마지막 줄을 확인할 수 없습니다."},
        {"answer": "마지막 줄은 최종 결론입니다.", "source_ids": ["doc-9"], "supported": True},
    ])
    sources = [
        {"chunk_id": "doc-0", "filename": "notes.md", "excerpt": "첫 부분입니다."},
        {"chunk_id": "doc-9", "filename": "notes.md", "excerpt": "마지막 줄은 최종 결론입니다."},
    ]

    result = ai.generate_grounded_answer("마지막 줄은?", sources)

    assert result == {"answer": "마지막 줄은 최종 결론입니다.", "source_ids": ["doc-9"]}
    assert len(completions.calls) == 3
    assert "doc-9" in completions.calls[2]["messages"][1]["content"]


def test_invalid_or_unverified_repair_fails_closed(monkeypatch):
    setup_fake_client(monkeypatch, [
        {"answer": "근거 없는 주장입니다.", "source_ids": ["not-a-source"]},
        {"supported": False, "source_ids": [], "reason": "초안에 인용된 유효한 출처가 없습니다."},
        {"answer": "근거 없는 최종 답변입니다.", "source_ids": ["not-a-source"], "supported": True},
    ])
    sources = [{"chunk_id": "doc-0", "filename": "notes.md", "excerpt": "확인 가능한 문장입니다."}]

    result = ai.generate_grounded_answer("질문", sources)

    assert result == {
        "answer": "업로드된 문서에서 이 질문을 뒷받침하는 근거를 찾지 못했습니다.",
        "source_ids": [],
    }


def test_workspace_plan_system_prompt_preserves_korean_request_language(monkeypatch):
    completions = setup_fake_client(monkeypatch, [{"answer": "분석 결과입니다.", "operations": []}])

    ai.generate_workspace_plan("Answer in Korean. Request: 이 폴더 구조를 설명해줘.", [])

    system_prompt = completions.calls[0]["messages"][0]["content"]
    assert "Respond in the language explicitly specified in the Request" in system_prompt
    assert "Never let the language of file contents determine the answer language" in system_prompt