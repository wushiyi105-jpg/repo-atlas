from __future__ import annotations

import re
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from repo_atlas.config import Settings
from repo_atlas.iface.web import create_app


@pytest.fixture()
def client(tmp_path):
    repo = tmp_path / "source"
    (repo / "shop").mkdir(parents=True)
    (repo / "main.py").write_text("from shop.orders import OrderService\n\ndef start():\n    return OrderService()\n",
                                  encoding="utf-8")
    (repo / "shop" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "shop" / "orders.py").write_text(
        "class OrderService:\n    def cancel(self, order_id: str):\n        return order_id\n", encoding="utf-8")
    (repo / "shop" / "inventory.py").write_text("def reserve():\n    return True\n", encoding="utf-8")
    settings = Settings(db_url="sqlite://", data_dir=tmp_path / "data",
                        secret_key=Fernet.generate_key().decode(), model_mode="mock")
    app = create_app(settings)
    with TestClient(app) as test_client:
        test_client.repo_path = str(repo)
        yield test_client


def create_project(client) -> str:
    response = client.post("/app/repositories/new", data={"name": "Order Service", "root_path": client.repo_path},
                           follow_redirects=True)
    assert response.status_code == 200
    repo = client.app.state.store.list_repositories()[0]
    assert repo.root_path == str(Path(client.repo_path).resolve())
    snapshot_id = repo.latest_snapshot_id
    paths = {item.path for item in client.app.state.store.list_files(snapshot_id)}
    assert paths == {"main.py", "shop/__init__.py", "shop/inventory.py", "shop/orders.py"}
    return snapshot_id


def test_landing_and_project_creation(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "读懂陌生仓库" in response.text
    snapshot_id = create_project(client)
    page = client.get(f"/app/snapshots/{snapshot_id}/map")
    assert page.status_code == 200
    assert "shop/orders.py" in page.text
    assert "STATIC IMPORT GRAPH" in page.text
    assert "模块地图与源码依据" in page.text


def test_source_reader_and_missing_object(client):
    snapshot_id = create_project(client)
    file = client.app.state.store.list_files(snapshot_id)[0]
    response = client.get(f"/app/snapshots/{snapshot_id}/files/{file.id}?line=1")
    assert response.status_code == 200
    assert "sha256" in response.text
    assert client.get("/app/snapshots/nope/map").status_code == 404
    phone = client.get(f"/app/snapshots/{snapshot_id}/map", headers={
        "user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148 Safari/604.1",
    })
    assert "切换地图" in phone.text
    assert '<table class="table">' in phone.text


def test_preferences_persist(client):
    client.post("/app/settings", data={"display_name": "本机罗", "default_view": "list",
                                       "export_format": "json"}, follow_redirects=True)
    page = client.get("/app/settings")
    assert "本机罗" in page.text
    assert 'value="list" selected' in page.text


def test_manual_guide_revision_and_export(client):
    snapshot_id = create_project(client)
    response = client.post("/app/guides/new", data={"snapshot_id": snapshot_id, "title": "入口记录",
                                                    "goal": "改订单取消"}, follow_redirects=True)
    assert response.status_code == 200
    guide = client.app.state.store.list_guides()[0]
    response = client.post(f"/app/guides/{guide.id}/save", data={
        "revision": str(guide.current_revision), "title": "入口记录", "status": "published",
        "heading": "目标与范围", "body": "订单取消需要核对状态机。",
    }, follow_redirects=True)
    assert response.status_code == 200
    saved = client.app.state.store.get_guide(guide.id)
    assert saved.current_revision == 2
    assert saved.status == "published"
    marked = client.get(f"/app/guides/{guide.id}/export?format=markdown")
    assert "订单取消需要核对状态机" in marked.text
    data = client.get(f"/app/guides/{guide.id}/export?format=json")
    assert data.headers["content-type"].startswith("application/json")


def test_guide_edit_keeps_unverified_refs_after_draft_publish_and_reorder(client):
    snapshot_id = create_project(client)
    store = client.app.state.store
    guide = store.create_guide(snapshot_id, "", "待核实记录", "验证保存链", [
        {"key": "sec_alpha", "heading": "入口", "body": "从订单入口开始。", "refs": [],
         "unverified": [{"path": "main.py", "start_line": 1, "end_line": 1,
                         "reason": "本任务没有实际读取该区间"}]},
        {"key": "sec_beta", "heading": "边界", "body": "取消操作需要状态检查。", "refs": [],
         "unverified": [{"path": "shop/orders.py", "start_line": 2, "end_line": 2,
                         "reason": "文件不在本任务已确认范围"}]},
    ])
    page = client.get(f"/app/guides/{guide.id}")
    assert "本任务没有实际读取该区间" in page.text
    assert "文件不在本任务已确认范围" in page.text

    drafted = client.post(f"/app/guides/{guide.id}/save", data=[
        ("revision", "1"), ("title", "待核实记录"), ("status", "draft"),
        ("section_key", "sec_beta"), ("heading", "边界（改）"), ("body", "取消操作需要状态检查。"),
        ("section_key", "sec_alpha"), ("heading", "入口（改）"), ("body", "从订单入口开始。"),
    ], follow_redirects=True)
    assert drafted.status_code == 200, drafted.text
    saved = store.get_guide(guide.id)
    assert [section["key"] for section in saved.sections] == ["sec_beta", "sec_alpha"]
    assert saved.sections[0]["unverified"][0]["reason"] == "文件不在本任务已确认范围"
    assert saved.sections[1]["unverified"][0]["reason"] == "本任务没有实际读取该区间"
    assert "待核实引用" in client.get(f"/app/guides/{guide.id}").text

    published = client.post(f"/app/guides/{guide.id}/save", data=[
        ("revision", "2"), ("title", "待核实记录"), ("status", "published"),
        ("section_key", "sec_alpha"), ("heading", "入口"), ("body", "从订单入口开始。"),
        ("section_key", "sec_beta"), ("heading", "边界"), ("body", "取消操作需要状态检查。"),
    ], follow_redirects=True)
    assert published.status_code == 200, published.text
    final = store.get_guide(guide.id)
    assert final.status == "published"
    assert final.current_revision == 3
    assert all(section.get("unverified") for section in final.sections)
    markdown = client.get(f"/app/guides/{guide.id}/export?format=markdown")
    assert markdown.text.count("待核实：") == 2
    payload = client.get(f"/app/guides/{guide.id}/export?format=json").json()
    assert all(section.get("unverified") for section in payload["sections"])


def test_ai_config_is_encrypted_and_confirmation_binds_config(client):
    response = client.post("/app/settings/ai", data={"base_url": "https://model.example/v1",
                                                     "model": "demo-model", "api_key": "secret-value-123"},
                           follow_redirects=True)
    assert response.status_code == 200
    config = client.app.state.store.get_ai_config()
    assert "secret-value-123" not in config.encrypted_key
    assert client.app.state.assistant.secrets.decrypt(config.encrypted_key) == "secret-value-123"
    page = client.get("/app/settings/ai")
    assert "secret-value-123" not in page.text
    assert config.key_hint in page.text


def test_confirmation_rejects_changed_config(client):
    snapshot_id = create_project(client)
    scope = [item.id for item in client.app.state.store.list_files(snapshot_id)]
    confirmation = client.app.state.assistant.create_confirmation(snapshot_id, "改订单取消", scope)
    client.app.state.assistant.save_config("https://other.example/v1", "other-model", "another-key")
    response = client.post(f"/app/assistant/confirm/{confirmation.id}", follow_redirects=False)
    assert response.status_code == 409
    assert "模型配置已变化" in response.text


def test_mock_model_task_generates_guide_with_tool_observations(client):
    snapshot_id = create_project(client)
    files = client.app.state.store.list_files(snapshot_id)
    selected = [item.id for item in files]
    assert selected
    preview = client.post("/app/assistant/preview", data={
        "snapshot_id": snapshot_id, "goal": "我要改订单取消，先看哪些文件", "scope": selected,
    })
    assert preview.status_code == 200, preview.text
    match = re.search(r'action="/app/assistant/confirm/(confirm_[^"]+)"', preview.text)
    assert match
    task_page = client.post(f"/app/assistant/confirm/{match.group(1)}", follow_redirects=True)
    assert task_page.status_code == 200
    tasks = client.app.state.store.list_tasks()
    assert tasks and tasks[0].status == "completed"
    checkpoint = tasks[0].checkpoint
    assert any(item["tool"] == "list_modules" for item in checkpoint["observations"])
    assert any(item["tool"] == "read_excerpt" for item in checkpoint["observations"] if item.get("ok"))
    guide = client.app.state.store.get_guide(tasks[0].result_guide_id)
    assert guide is not None
    assert guide.sections
    assert any(section.get("refs") for section in guide.sections)


def test_form_imports_two_selected_projects_without_workdir_fallback(client, tmp_path):
    first = tmp_path / "first-project"
    second = tmp_path / "second-project"
    first.mkdir()
    second.mkdir()
    (first / "first_only.py").write_text("FIRST_UNIQUE = 'first-project-file'\n", encoding="utf-8")
    (second / "second_only.py").write_text("SECOND_UNIQUE = 'second-project-file'\n", encoding="utf-8")
    for name, path, _unique in [
        ("First", first, "first-project-file"),
        ("Second", second, "second-project-file"),
    ]:
        response = client.post("/app/repositories/new", data={"name": name, "root_path": f"  {path}  "},
                               follow_redirects=True)
        assert response.status_code == 200, response.text
        assert name in response.text
    repos = client.app.state.store.list_repositories()
    assert {repo.name for repo in repos} == {"First", "Second"}
    assert {repo.root_path for repo in repos} == {str(first.resolve()), str(second.resolve())}
    expected_text = {"First": "first-project-file", "Second": "second-project-file"}
    for repo in repos:
        files = client.app.state.store.list_files(repo.latest_snapshot_id)
        assert len(files) == 1
        assert files[0].path in {"first_only.py", "second_only.py"}
        assert "repo_atlas/" not in files[0].path
        assert expected_text[repo.name] in files[0].text
    before = len(repos)
    invalid = client.post("/app/repositories/new", data={"name": "Empty", "root_path": "   "},
                          follow_redirects=True)
    assert invalid.status_code == 422
    assert "请填写本机目录" in invalid.text
    assert len(client.app.state.store.list_repositories()) == before
