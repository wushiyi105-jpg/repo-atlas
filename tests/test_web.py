from __future__ import annotations

import re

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
    return repo.latest_snapshot_id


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
