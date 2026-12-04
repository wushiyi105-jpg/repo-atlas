from __future__ import annotations

import threading
import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from repo_atlas.adapters.db import Base, SqlStore, make_engine
from repo_atlas.adapters.filesystem import LocalSourceReader
from repo_atlas.adapters.model_client import MockModel, build_model
from repo_atlas.adapters.security import SecretBox
from repo_atlas.app.assistant import AssistantService
from repo_atlas.app.catalog import CatalogService
from repo_atlas.app.guides import GuideService
from repo_atlas.config import Settings
from repo_atlas.domain.errors import ConfigChanged, RevisionConflict, TaskConflict
from repo_atlas.iface.web import create_app


def build_store(tmp_path):
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = SqlStore(sessionmaker(bind=engine, expire_on_commit=False, future=True))
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "orders.py").write_text("def cancel(order_id):\n    return order_id\n", encoding="utf-8")
    _repo, snapshot = CatalogService(store, LocalSourceReader()).create_repository("Test", str(repo_dir))
    return store, snapshot


def build_assistant(store, tmp_path, model=None, **kwargs):
    return AssistantService(
        store, SecretBox(Fernet.generate_key().decode(), tmp_path / "keys"),
        model or MockModel(), model_mode="mock", **kwargs,
    )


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
    assistant = AssistantService(store, SecretBox(Fernet.generate_key().decode(), tmp_path / "keys"),
                                 build_model("mock"), model_mode="mock")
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
                                 model, model_mode="mock")
    task = store.create_task(snapshot.id, "change cancel", (store.list_files(snapshot.id)[0].id,), 3,
                             config_fingerprint=assistant.config_fingerprint(),
                             deadline_at=time.time() + 60)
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


def test_config_change_after_confirm_pauses_without_sending_and_reconfirm_continues(tmp_path):
    store, snapshot = build_store(tmp_path)
    assistant = build_assistant(store, tmp_path)
    assistant.save_config("https://a.example/v1", "model-a", "key-a")
    files = store.list_files(snapshot.id)
    confirmation = assistant.create_confirmation(snapshot.id, "change cancel", [item.id for item in files])
    with pytest.raises(TaskConflict):
        assistant.confirm(confirmation.id, page_fingerprint="stale-page-fingerprint")
    assert not store.get_confirmation(confirmation.id).used
    task = assistant.confirm(confirmation.id, page_fingerprint=assistant.config_fingerprint())
    assistant.save_config("https://b.example/v1", "model-b", "key-b")
    assistant.run(task.id)
    paused = store.get_task(task.id)
    assert paused.status == "awaiting_confirmation"
    assert paused.model_attempts == 0
    assert store.count_model_calls(task.id) == 0
    reconfirmation = assistant.create_reconfirmation(task.id)
    assert reconfirmation.task_id == task.id
    resumed = assistant.confirm(reconfirmation.id, page_fingerprint=assistant.config_fingerprint())
    assert resumed.status == "queued"
    assert resumed.config_fingerprint == assistant.config_fingerprint()
    assistant.run(resumed.id)
    finished = store.get_task(task.id)
    assert finished.status == "completed"
    assert store.count_model_calls(task.id) > 0


def test_config_change_between_model_calls_stops_before_second_destination(tmp_path):
    class SwitchingModel(MockModel):
        assistant = None

        def __init__(self):
            super().__init__()
            self.switched = False

        def respond(self, capability, context, config):
            if not self.switched:
                self.switched = True
                self.assistant.save_config("https://b.example/v1", "model-b", "key-b")
            return super().respond(capability, context, config)

    store, snapshot = build_store(tmp_path)
    model = SwitchingModel()
    assistant = build_assistant(store, tmp_path, model=model, max_model_calls=8)
    model.assistant = assistant
    assistant.save_config("https://a.example/v1", "model-a", "key-a")
    files = store.list_files(snapshot.id)
    confirmation = assistant.create_confirmation(snapshot.id, "change cancel", [item.id for item in files])
    task = assistant.confirm(confirmation.id)
    assistant.run(task.id)
    paused = store.get_task(task.id)
    assert paused.status == "awaiting_confirmation"
    assert paused.model_attempts == 1
    assert store.count_model_calls(task.id) == 1
    reconfirmation = assistant.create_reconfirmation(task.id)
    resumed = assistant.confirm(reconfirmation.id, page_fingerprint=assistant.config_fingerprint())
    assistant.run(resumed.id)
    assert store.get_task(task.id).status == "completed"


def test_one_model_call_uses_the_same_config_snapshot_for_check_and_http_request(tmp_path, monkeypatch):
    class SwapAfterFirstRead:
        def __init__(self, inner, first, second):
            self.inner = inner
            self.first = first
            self.second = second
            self.calls = 0

        def get_ai_config(self):
            self.calls += 1
            return self.first if self.calls == 1 else self.second

        def __getattr__(self, name):
            return getattr(self.inner, name)

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": '{"action":"finish","args":{"reason":"snapshot test"}}'}}]}

    captured = []

    def fake_post(url, headers, json, timeout):
        captured.append({"url": url, "headers": headers, "json": json})
        return FakeResponse()

    from repo_atlas.adapters.model_client import OpenAICompatibleModel
    monkeypatch.setattr("httpx.post", fake_post)
    store, snapshot = build_store(tmp_path)
    assistant = AssistantService(store, SecretBox(Fernet.generate_key().decode(), tmp_path / "keys"),
                                 OpenAICompatibleModel(), model_mode="live")
    first = assistant.save_config("https://a.example/v1", "model-a", "key-a")
    fingerprint = assistant.config_fingerprint()
    second = assistant.save_config("https://b.example/v1", "model-b", "key-b")
    file = store.list_files(snapshot.id)[0]
    task = store.create_task(snapshot.id, "change cancel", (file.id,), 3,
                             config_fingerprint=fingerprint, deadline_at=time.time() + 60)
    now = time.time()
    assert store.acquire_task(task.id, "owner-a", now, now + 60)
    swapped = SwapAfterFirstRead(store, first, second)
    assistant.store = swapped
    response = assistant._call(task, "owner-a", {"observations": []}, "plan", {"goal": "snapshot test"})
    assert response["action"] == "finish"
    assert swapped.calls == 1
    assert len(captured) == 1
    assert captured[0]["url"] == "https://a.example/v1/chat/completions"
    assert captured[0]["json"]["model"] == "model-a"
    assert captured[0]["headers"]["Authorization"] == "Bearer key-a"


def test_config_change_after_failure_requires_reconfirmation_before_resume(tmp_path):
    store, snapshot = build_store(tmp_path)
    assistant = build_assistant(store, tmp_path, model=MockModel(fail_capability="judge"))
    assistant.save_config("https://a.example/v1", "model-a", "key-a")
    files = store.list_files(snapshot.id)
    confirmation = assistant.create_confirmation(snapshot.id, "change cancel", [item.id for item in files])
    task = assistant.confirm(confirmation.id)
    assistant.run(task.id)
    failed = store.get_task(task.id)
    assert failed.status == "failed"
    assistant.save_config("https://b.example/v1", "model-b", "key-b")
    with pytest.raises(ConfigChanged):
        assistant.resume(task.id)
    reconfirmation = assistant.create_reconfirmation(task.id)
    resumed = assistant.confirm(reconfirmation.id, page_fingerprint=assistant.config_fingerprint())
    assistant.run(resumed.id)
    assert store.get_task(task.id).status == "completed"


def test_expired_running_task_resumes_from_existing_guide_with_zero_model_calls(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "orders.py").write_text("def cancel(order_id):\n    return order_id\n", encoding="utf-8")
    settings = Settings(db_url="sqlite://", data_dir=tmp_path / "data",
                        secret_key=Fernet.generate_key().decode(), model_mode="mock")
    app = create_app(settings)
    with TestClient(app) as client:
        client.post("/app/repositories/new", data={"name": "Recovered", "root_path": str(repo)},
                    follow_redirects=True)
        store = app.state.store
        assistant = app.state.assistant
        snapshot = store.list_repositories()[0]
        file = store.list_files(snapshot.latest_snapshot_id)[0]
        task = store.create_task(snapshot.latest_snapshot_id, "recover finished guide", (file.id,), 3,
                                 config_fingerprint=assistant.config_fingerprint(),
                                 deadline_at=time.time() + 60)
        old_now = time.time() - 10
        assert store.acquire_task(task.id, "dead-process", old_now, old_now + 1)
        guide = store.create_guide(snapshot.latest_snapshot_id, task.id, "Recovered guide",
                                   "recover finished guide",
                                   [{"heading": "A", "body": "already generated", "refs": []}])
        store.save_checkpoint(task.id, "dead-process", "completed",
                              {"phase": "done", "observations": []})
        response = client.post(f"/app/tasks/{task.id}/resume", follow_redirects=True)
        assert response.status_code == 200
        finished = store.get_task(task.id)
        assert finished.status == "completed"
        assert finished.result_guide_id == guide.id
        assert store.count_model_calls(task.id) == 0
        assert finished.model_attempts == 0
        assert guide.id in response.text


def test_model_budget_counts_failed_attempts_and_blocks_before_request(tmp_path):
    store, snapshot = build_store(tmp_path)
    assistant = build_assistant(store, tmp_path, model=MockModel(fail_capability="judge"), max_model_calls=2)
    assistant.save_config("https://a.example/v1", "model-a", "key-a")
    file = store.list_files(snapshot.id)[0]
    confirmation = assistant.create_confirmation(snapshot.id, "change cancel", [file.id])
    task = assistant.confirm(confirmation.id)
    assistant.run(task.id)
    failed = store.get_task(task.id)
    assert failed.status == "failed"
    assert failed.model_attempts == 2
    assert failed.model_successes == 1
    assert store.count_model_calls(task.id) == 2
    assert assistant.resume(task.id)
    assistant.run(task.id)
    blocked = store.get_task(task.id)
    assert blocked.status == "failed"
    assert "预算" in blocked.error or "截止" in blocked.error
    assert store.count_model_calls(task.id) == 2


def test_expired_deadline_and_stale_owner_prevent_new_requests(tmp_path):
    store, snapshot = build_store(tmp_path)
    assistant = build_assistant(store, tmp_path, max_model_calls=8)
    file = store.list_files(snapshot.id)[0]
    expired = store.create_task(snapshot.id, "deadline", (file.id,), 3,
                                config_fingerprint=assistant.config_fingerprint(),
                                deadline_at=time.time() - 1)
    assistant.run(expired.id)
    expired_after = store.get_task(expired.id)
    assert expired_after.status == "failed"
    assert "截止" in expired_after.error
    assert store.count_model_calls(expired.id) == 0

    task = store.create_task(snapshot.id, "lease owner", (file.id,), 3,
                             config_fingerprint=assistant.config_fingerprint(),
                             deadline_at=time.time() + 60)
    now = time.time()
    assert store.acquire_task(task.id, "owner-a", now, now + 30)
    assert store.reserve_model_attempt(task.id, "owner-a", now, 8)
    assert not store.reserve_model_attempt(task.id, "owner-b", now, 8)
    assert store.count_model_calls(task.id) == 0


def test_guide_refs_require_task_scope_and_actual_read_window(tmp_path):
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    store = SqlStore(sessionmaker(bind=engine, expire_on_commit=False, future=True))
    repo_dir = tmp_path / "refs"
    repo_dir.mkdir()
    (repo_dir / "a.py").write_text("def one():\n    return 1\n\ndef two():\n    return 2\n", encoding="utf-8")
    (repo_dir / "b.py").write_text("def other():\n    return 3\n", encoding="utf-8")
    _repo, snapshot = CatalogService(store, LocalSourceReader()).create_repository("Refs", str(repo_dir))
    files = {item.path: item for item in store.list_files(snapshot.id)}
    sections = GuideService(store).normalize_sections(
        snapshot.id,
        [{
            "heading": "Claim",
            "body": "只有实际读到的区间可以作为依据。",
            "refs": [
                {"path": "a.py", "start_line": 1, "end_line": 2},
                {"path": "b.py", "start_line": 1, "end_line": 1},
                {"path": "a.py", "start_line": 2, "end_line": 4},
                {"path": "missing.py", "start_line": 1, "end_line": 1},
            ],
        }],
        scope={files["a.py"].id},
        read_windows=[{"file_id": files["a.py"].id, "start_line": 1, "end_line": 2}],
        require_read=True,
    )
    assert len(sections[0]["refs"]) == 1
    assert sections[0]["refs"][0]["sha256"] == files["a.py"].sha256
    reasons = [item["reason"] for item in sections[0]["unverified"]]
    assert any("不在本任务已确认范围" in reason for reason in reasons)
    assert any("没有实际读取" in reason for reason in reasons)
    assert any("不在当前快照" in reason for reason in reasons)
    manual = GuideService(store).normalize_sections(
        snapshot.id, [{"heading": "Manual", "body": "手工引用", "refs": [
            {"path": "a.py", "start_line": 1, "end_line": 3},
        ]}])
    assert manual[0]["refs"][0]["sha256"] == files["a.py"].sha256


def test_tool_error_is_observed_and_planner_chooses_different_action(tmp_path):
    class ErrorThenRecoverModel(MockModel):
        def __init__(self):
            super().__init__()
            self.actions = []
            self.contexts = []

        def respond(self, capability, context, config):
            if capability == "plan":
                self.contexts.append(context)
                observations = context.get("observations", [])
                ok_inventory = any(item.get("tool") == "list_modules" and item.get("ok")
                                   for item in observations)
                failed_read = any(item.get("tool") == "read_excerpt" and not item.get("ok")
                                  for item in observations)
                if failed_read and not ok_inventory:
                    decision = {"action": "list_modules", "args": {"prefix": ""},
                                "reason": "读取被拒绝，改用有界模块清单"}
                elif not ok_inventory:
                    decision = {"action": "read_excerpt",
                                "args": {"file_id": "file_missing", "start_line": 1, "end_line": 2},
                                "reason": "先尝试一个不存在于范围的入口"}
                else:
                    decision = super()._plan(context)
                self.actions.append(decision["action"])
                return decision
            return super().respond(capability, context, config)

    store, snapshot = build_store(tmp_path)
    model = ErrorThenRecoverModel()
    assistant = build_assistant(store, tmp_path, model=model)
    assistant.save_config("https://a.example/v1", "model-a", "key-a")
    file = store.list_files(snapshot.id)[0]
    confirmation = assistant.create_confirmation(snapshot.id, "change cancel", [file.id])
    task = assistant.confirm(confirmation.id)
    assistant.run(task.id)
    finished = store.get_task(task.id)
    assert finished.status == "completed"
    observations = finished.checkpoint["observations"]
    assert observations[0]["tool"] == "read_excerpt"
    assert observations[0]["ok"] is False
    assert observations[0]["source"] == "tool"
    assert "只允许当前快照" in observations[0]["error"]
    assert observations[1]["tool"] == "list_modules"
    assert observations[1]["ok"] is True
    assert model.actions[:2] == ["read_excerpt", "list_modules"]
    assert any(any(item.get("ok") is False for item in context.get("observations", []))
               for context in model.contexts[1:])
    assert assistant._empty_result({"query": "none", "hits": []}) is True
