from __future__ import annotations

import threading
import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from repo_atlas.adapters.db import Base, SqlStore, make_engine
from repo_atlas.adapters.security import SecretBox
from repo_atlas.app.assistant import AssistantService
from repo_atlas.app.catalog import CatalogService
from repo_atlas.config import Settings
from repo_atlas.domain.errors import RevisionConflict
from repo_atlas.iface.web import create_app


def build_store(tmp_path):
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = SqlStore(sessionmaker(bind=engine, expire_on_commit=False, future=True))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "orders.py").write_text("def cancel(order_id):\n    return order_id\n", encoding="utf-8")
    _repo, snapshot = CatalogService(store).create_repository("Test", str(repo_dir))
    return store, snapshot


def test_lease_allows_one_executor_and_takes_over_after_expiry(tmp_path):
    store, snapshot = build_store(tmp_path)
    task = store.create_task(snapshot.id, "change cancel", (store.list_files(snapshot.id)[0].id,), 3)
    now = time.time()
    assert store.acquire_task(task.id, "owner-a", now, now + 60)
    assert not store.acquire_task(task.id, "owner-b", now, now + 60)
    assert store.acquire_task(task.id, "owner-b", now + 61, now + 120)
    assert store.get_task(task.id).lease_owner == "owner-b"


def test_cancel_queued_task_and_resume_after_failure(tmp_path):
    store, snapshot = build_store(tmp_path)
    task = store.create_task(snapshot.id, "change cancel", (store.list_files(snapshot.id)[0].id,), 3)
    store.request_cancel(task.id)
    assert store.get_task(task.id).status == "cancelled"

    task2 = store.create_task(snapshot.id, "change cancel", (store.list_files(snapshot.id)[0].id,), 3)
    now = time.time()
    assert store.acquire_task(task2.id, "owner-a", now, now + 30)
    store.fail_task(task2.id, "owner-a", "provider timeout")
    assert store.get_task(task2.id).status == "failed"
    assert store.prepare_resume(task2.id)
    assert store.acquire_task(task2.id, "owner-b", now + 5, now + 40)
    assert store.get_task(task2.id).attempts == 2


def test_guide_revision_conflict_and_idempotent_task_guide(tmp_path):
    store, snapshot = build_store(tmp_path)
    guide = store.create_guide(snapshot.id, "task_same", "Entry", "goal", [{"heading": "A", "body": "one", "refs": []}])
    again = store.create_guide(snapshot.id, "task_same", "Entry", "goal", [{"heading": "A", "body": "two", "refs": []}])
    assert guide.id == again.id
    updated = store.save_guide_revision(guide.id, [{"heading": "A", "body": "two", "refs": []}], 1, "Entry", "draft")
    assert updated.current_revision == 2
    with pytest.raises(RevisionConflict):
        store.save_guide_revision(guide.id, [{"heading": "A", "body": "three", "refs": []}], 1, "Entry", "draft")


def test_reference_resolution_checks_hash_and_bounds(tmp_path):
    store, snapshot = build_store(tmp_path)
    assistant = AssistantService(store, SecretBox(Fernet.generate_key().decode(), tmp_path / "keys"), "mock")
    file = store.list_files(snapshot.id)[0]
    task = store.create_task(snapshot.id, "check references", (file.id,), 3)
    good = assistant._execute_tool(task, "resolve_reference", {
        "file_id": file.id, "sha256": file.sha256, "start_line": 1, "end_line": min(3, file.line_count),
    })
    assert good["resolved"] is True
    stale = assistant._execute_tool(task, "resolve_reference", {
        "file_id": file.id, "sha256": "0" * 64, "start_line": 1, "end_line": 1,
    })
    assert stale["resolved"] is False
    assert stale["hash_matches"] is False


def test_in_progress_cancel_stops_before_the_next_model_call(tmp_path):
    class BlockingModel:
        def __init__(self):
            self.started = threading.Event()
            self.release = threading.Event()

        def respond(self, capability, context, config):
            assert capability == "plan"
            self.started.set()
            self.release.wait(3)
            return {"action": "list_modules", "args": {"prefix": ""}, "reason": "blocked test"}

    store, snapshot = build_store(tmp_path)
    model = BlockingModel()
    assistant = AssistantService(store, SecretBox(Fernet.generate_key().decode(), tmp_path / "keys"),
                                 "mock", model=model)
    task = store.create_task(snapshot.id, "change cancel", (store.list_files(snapshot.id)[0].id,), 3)
    worker = threading.Thread(target=assistant.run, args=(task.id,))
    worker.start()
    assert model.started.wait(3)
    assistant.cancel(task.id)
    assert store.get_task(task.id).status == "cancel_requested"
    model.release.set()
    worker.join(5)
    assert not worker.is_alive()
    assert store.get_task(task.id).status == "cancelled"


def test_failed_task_resumes_through_http_and_finalizes_once(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "orders.py").write_text("class OrderService:\n    def cancel(self, order_id):\n        return order_id\n",
                                     encoding="utf-8")
    settings = Settings(db_url="sqlite://", data_dir=tmp_path / "data",
                        secret_key=Fernet.generate_key().decode(), model_mode="mock_fail_once")
    app = create_app(settings)
    with TestClient(app) as client:
        client.post("/app/repositories/new", data={"name": "Task Repo", "root_path": str(repo)}, follow_redirects=True)
        snapshot = app.state.store.list_repositories()[0]
        files = app.state.store.list_files(snapshot.latest_snapshot_id)
        preview = client.post("/app/assistant/preview", data={
            "snapshot_id": snapshot.latest_snapshot_id,
            "goal": "改订单取消",
            "scope": [item.id for item in files],
        })
        confirmation = preview.text.split('/app/assistant/confirm/')[1].split('"')[0]
        client.post(f"/app/assistant/confirm/{confirmation}", follow_redirects=True)
        task = app.state.store.list_tasks()[0]
        assert task.status == "failed"
        assert "模拟 judge" in task.error
        resumed = client.post(f"/app/tasks/{task.id}/resume", follow_redirects=True)
        assert resumed.status_code == 200
        finished = app.state.store.get_task(task.id)
        assert finished.status == "completed"
        assert finished.result_guide_id
        assert len(app.state.store.list_guides()) == 1
