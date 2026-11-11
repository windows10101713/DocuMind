from fastapi.testclient import TestClient
from io import BytesIO
from zipfile import ZipFile

import app.main as main
import app.workspaces as workspaces


def test_analysis_is_read_only_and_edit_mode_requires_apply(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(workspaces, "WORKSPACE_ROOT", tmp_path / "workspaces")
    workspaces.WORKSPACE_ROOT.mkdir(parents=True)
    workspaces.CHANGESETS.clear()
    client, user = test_account_factory()
    workspace_id, root = workspaces._create_workspace("sample", user["id"])
    source = root / "README.md"
    source.write_text("# Before", encoding="utf-8")
    captured = {}

    def generate_plan(prompt, files):
        captured["prompt"] = prompt
        return {
            "answer": "README의 제목은 Before입니다.",
            "operations": [{
                "operation": "write",
                "path": "README.md",
                "content": "# After",
                "reason": "제목을 변경합니다.",
            }],
        }

    monkeypatch.setattr(workspaces, "generate_workspace_plan", generate_plan)
    analysis = client.post(
        f"/api/workspaces/{workspace_id}/assistant",
        json={"mode": "analysis", "prompt": "README 제목이 뭐야?"},
    )
    assert analysis.status_code == 200
    assert "Read-only analysis mode" in captured["prompt"]
    assert "Answer in Korean" in captured["prompt"]
    assert analysis.json()["operations"] == []
    assert analysis.json()["id"] is None
    assert source.read_text(encoding="utf-8") == "# Before"
    assert not workspaces.CHANGESETS

    edit = client.post(
        f"/api/workspaces/{workspace_id}/assistant",
        json={"mode": "edit", "prompt": "README 제목을 After로 바꿔줘."},
    )
    assert edit.status_code == 200
    assert edit.json()["mode"] == "edit"
    assert "Answer in Korean" in captured["prompt"]
    assert len(edit.json()["operations"]) == 1
    assert edit.json()["operations"][0]["expected_size"] == len(b"# Before")
    assert edit.json()["operations"][0]["proposed_size"] == len(b"# After")
    assert source.read_text(encoding="utf-8") == "# Before"

    applied = client.post(
        f"/api/workspaces/{workspace_id}/changes/{edit.json()['id']}/apply",
        json={"confirm": True},
    )
    assert applied.status_code == 200
    assert source.read_text(encoding="utf-8") == "# After"


def test_large_workspace_source_file_uses_exact_patch_without_truncating_tail(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(workspaces, "WORKSPACE_ROOT", tmp_path / "workspaces")
    workspaces.WORKSPACE_ROOT.mkdir(parents=True)
    workspaces.CHANGESETS.clear()
    client, account = test_account_factory()
    workspace_id, root = workspaces._create_workspace("large-code", account["id"])
    filler = "\n".join(f"int filler_{index} = {index};" for index in range(30_000))
    original = f"// retained source\n{filler}\nVALUE_TO_CHANGE = 1;\nTAIL_SENTINEL"
    source = root / "firmware.cpp"
    source.write_bytes(original.encode("utf-8"))
    expected = original.replace("VALUE_TO_CHANGE = 1;", "VALUE_TO_CHANGE = 2;")
    captured = {}

    def generate_plan(prompt, files):
        captured["content"] = files[0]["content"]
        return {"answer": "고유 구간만 수정합니다.", "operations": [{
            "operation": "patch",
            "path": "firmware.cpp",
            "patches": [{"find": "VALUE_TO_CHANGE = 1;", "replacement": "VALUE_TO_CHANGE = 2;"}],
            "reason": "요청한 상수만 변경합니다.",
        }]}

    monkeypatch.setattr(workspaces, "generate_workspace_plan", generate_plan)
    proposal = client.post(
        f"/api/workspaces/{workspace_id}/assistant",
        json={"mode": "edit", "prompt": "VALUE_TO_CHANGE 값을 2로 바꿔줘"},
    )

    assert proposal.status_code == 200
    operation = proposal.json()["operations"][0]
    assert len(captured["content"]) == len(original)
    assert operation["expected_size"] == len(original.encode("utf-8"))
    assert operation["proposed_size"] == len(expected.encode("utf-8"))
    assert operation["content"] == expected
    assert source.read_text(encoding="utf-8") == original

    applied = client.post(
        f"/api/workspaces/{workspace_id}/changes/{proposal.json()['id']}/apply",
        json={"confirm": True},
    )

    assert applied.status_code == 200
    assert source.read_text(encoding="utf-8") == expected


def test_workspaces_are_isolated_between_accounts(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(workspaces, "WORKSPACE_ROOT", tmp_path / "workspaces")
    workspaces.WORKSPACE_ROOT.mkdir(parents=True)
    owner, owner_account = test_account_factory("folder-owner@example.test")
    other, _ = test_account_factory("folder-other@example.test")
    workspace_id, root = workspaces._create_workspace("private", owner_account["id"])
    (root / "README.md").write_text("private", encoding="utf-8")

    owner_list = owner.get("/api/workspaces")
    other_list = other.get("/api/workspaces")
    assert owner_list.status_code == 200
    assert [item["id"] for item in owner_list.json()["items"]] == [workspace_id]
    assert other_list.status_code == 200
    assert other_list.json()["items"] == []
    assert other.get(f"/api/workspaces/{workspace_id}/files").status_code == 404
    assert other.get(f"/api/workspaces/{workspace_id}/raw-file", params={"path": "README.md"}).status_code == 404
    assert other.get(f"/api/workspaces/{workspace_id}/download").status_code == 404
    assert other.request("DELETE", f"/api/workspaces/{workspace_id}", json={"confirm": True}).status_code == 404


def test_workspace_download_contains_user_files_without_internal_metadata(monkeypatch, tmp_path, test_account_factory):
    monkeypatch.setattr(workspaces, "WORKSPACE_ROOT", tmp_path / "workspaces")
    workspaces.WORKSPACE_ROOT.mkdir(parents=True)
    client, account = test_account_factory()
    workspace_id, root = workspaces._create_workspace("export", account["id"])
    (root / "README.md").write_text("# Saved locally", encoding="utf-8")
    (root / "nested").mkdir()
    (root / "nested" / "notes.txt").write_text("Updated notes", encoding="utf-8")

    raw_file = client.get(f"/api/workspaces/{workspace_id}/raw-file", params={"path": "nested/notes.txt"})
    assert raw_file.status_code == 200
    assert raw_file.content == b"Updated notes"

    response = client.get(f"/api/workspaces/{workspace_id}/download")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {"README.md", "nested/notes.txt"}
        assert archive.read("README.md") == b"# Saved locally"
        assert archive.read("nested/notes.txt") == b"Updated notes"