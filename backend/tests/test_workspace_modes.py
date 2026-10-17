from fastapi.testclient import TestClient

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
    assert len(edit.json()["operations"]) == 1
    assert source.read_text(encoding="utf-8") == "# Before"

    applied = client.post(
        f"/api/workspaces/{workspace_id}/changes/{edit.json()['id']}/apply",
        json={"confirm": True},
    )
    assert applied.status_code == 200
    assert source.read_text(encoding="utf-8") == "# After"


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
    assert other.request("DELETE", f"/api/workspaces/{workspace_id}", json={"confirm": True}).status_code == 404