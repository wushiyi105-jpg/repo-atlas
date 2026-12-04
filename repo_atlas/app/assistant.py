"""Confirmation, leased task execution, tool feedback and guide finalization."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict

from repo_atlas.app.guides import GuideService
from repo_atlas.domain.errors import (
    BudgetExceeded,
    ConfigChanged,
    DeadlineExceeded,
    ModelFailure,
    NotFound,
    TaskConflict,
    ValidationFailure,
)
from repo_atlas.domain.records import AIConfigRecord, ConfirmationRecord, TaskRecord
from repo_atlas.ports.models import ModelConfig, ModelPort
from repo_atlas.ports.secrets import SecretCodec
from repo_atlas.ports.store import Store


class ToolExecutionError(RuntimeError):
    """A registered tool rejected its arguments or source scope."""


class AssistantService:
    def __init__(self, store: Store, secrets: SecretCodec, model: ModelPort, *, model_mode: str = "live",
                 confirmation_ttl: int = 900, max_model_calls: int = 8,
                 task_deadline_seconds: int = 600, lease_seconds: int = 180) -> None:
        self.store = store
        self.secrets = secrets
        self.model = model
        self.model_mode = model_mode
        self.confirmation_ttl = confirmation_ttl
        self.max_model_calls = max_model_calls
        self.task_deadline_seconds = task_deadline_seconds
        self.lease_seconds = lease_seconds
        self.guides = GuideService(store)

    # -- model settings --------------------------------------------------
    def config_fingerprint(self, config: AIConfigRecord | None = None) -> str:
        config = config if config is not None else self.store.get_ai_config()
        if not config:
            return self.secrets.fingerprint("", "", "")
        return self.secrets.fingerprint(config.base_url, config.model, config.encrypted_key)

    def save_config(self, base_url: str, model: str, api_key: str) -> AIConfigRecord:
        if not base_url.startswith(("http://", "https://")):
            raise ValidationFailure("模型地址必须以 http:// 或 https:// 开头")
        if not model.strip():
            raise ValidationFailure("请填写模型名")
        encrypted = self.secrets.encrypt(api_key.strip()) if api_key.strip() else ""
        hint = self.secrets.hint(api_key.strip()) if api_key.strip() else ""
        return self.store.save_ai_config(base_url, model, encrypted, hint)

    def test_connection(self) -> str:
        config = self.store.get_ai_config()
        if self.model_mode.startswith("mock"):
            if not config or not config.base_url:
                raise ValidationFailure("先保存模型地址和模型名")
            self.store.mark_ai_verified()
            return "模拟模型连接成功；CI 未使用真实 Key，也未发出外部网络请求。"
        if not config or not config.encrypted_key:
            raise ValidationFailure("先保存模型地址、模型名和 Key")
        key = self.secrets.decrypt(config.encrypted_key)
        destination = f"{config.base_url} · {config.model}"
        try:
            self.model.respond("plan", {"goal": "connection test", "observations": []},
                               ModelConfig(config.base_url, config.model, key))
        except (ModelFailure, ValidationFailure) as exc:
            raise ValidationFailure(f"连接测试失败（{destination}）：{exc}") from exc
        except Exception as exc:
            raise ValidationFailure(f"连接测试失败（{destination}）：{type(exc).__name__}") from exc
        self.store.mark_ai_verified()
        return "模型返回了可解析的 JSON。真实质量仍需用你的代码范围自行验证。"

    def _config_snapshot(self) -> tuple[AIConfigRecord | None, str]:
        """Read the model settings once for a single decision.

        A task is confirmed against one destination.  Reading the settings again
        after the lease/budget checks could silently swap that destination, so
        callers must use the same record for the fingerprint and the request.
        """
        config = self.store.get_ai_config()
        return config, self.config_fingerprint(config)

    def _model_config(self, config: AIConfigRecord | None) -> ModelConfig:
        if self.model_mode.startswith("mock"):
            return ModelConfig("mock://local", "mock-decision", "mock")
        if not config or not config.encrypted_key or not config.base_url or not config.model:
            raise ValidationFailure("尚未配置模型；静态地图和手工指南仍可使用")
        return ModelConfig(config.base_url, config.model, self.secrets.decrypt(config.encrypted_key))

    # -- confirmation ----------------------------------------------------
    def create_confirmation(self, snapshot_id: str, goal: str, scope: list[str],
                            task_id: str = "") -> ConfirmationRecord:
        goal = goal.strip()
        if not goal:
            raise ValidationFailure("请写清要改什么")
        if len(goal) > 2000:
            raise ValidationFailure("目标过长，请压缩到 2000 字以内")
        available = {item.id for item in self.store.list_files(snapshot_id)}
        selected = tuple(dict.fromkeys(item for item in scope if item in available))
        if not selected:
            raise ValidationFailure("至少选择一个代码范围")
        return self.store.create_confirmation(goal, snapshot_id, selected, self.config_fingerprint(),
                                              time.time() + self.confirmation_ttl, task_id=task_id)

    def needs_reconfirmation(self, task: TaskRecord) -> bool:
        return not task.config_fingerprint or task.config_fingerprint != self.config_fingerprint()

    def create_reconfirmation(self, task_id: str) -> ConfirmationRecord:
        task = self.store.get_task(task_id)
        if not task:
            raise NotFound("任务不存在")
        if task.status in {"completed", "cancelled"}:
            raise TaskConflict("已结束或已取消的任务不需要重新确认配置")
        if not self.needs_reconfirmation(task):
            raise TaskConflict("任务当前配置与已确认版本一致，不需要重新确认")
        return self.create_confirmation(task.snapshot_id, task.goal, list(task.scope), task_id=task.id)

    def confirm(self, confirmation_id: str, page_fingerprint: str = "") -> TaskRecord:
        confirmation = self.store.get_confirmation(confirmation_id)
        if not confirmation:
            raise NotFound("确认凭据不存在")
        if confirmation.used:
            raise TaskConflict("该确认凭据已经使用")
        if confirmation.expires_at < time.time():
            raise TaskConflict("确认已过期，请重新预览范围")
        current = self.config_fingerprint()
        if page_fingerprint and page_fingerprint != current:
            raise TaskConflict("页面上的模型配置已经不是当前配置，请刷新后重新确认")
        if confirmation.config_fingerprint != current:
            raise TaskConflict("模型配置已变化，请重新确认来源、范围和配置")
        if not self.store.consume_confirmation(confirmation_id):
            raise TaskConflict("该确认凭据已被其他请求使用")
        deadline = time.time() + self.task_deadline_seconds
        if confirmation.task_id:
            task = self.store.get_task(confirmation.task_id)
            if not task:
                raise NotFound("待重新确认的任务不存在")
            if task.snapshot_id != confirmation.snapshot_id or task.scope != confirmation.scope:
                raise TaskConflict("任务的范围已变化，请重新预览")
            if task.status not in {"awaiting_confirmation", "failed", "paused"}:
                raise TaskConflict("任务当前状态不能通过重新确认继续")
            if not self.store.requeue_after_confirmation(task.id, current, deadline):
                raise TaskConflict("任务未能重新排队，请刷新任务状态")
            refreshed = self.store.get_task(task.id)
            assert refreshed is not None
            return refreshed
        return self.store.create_task(confirmation.snapshot_id, confirmation.goal, confirmation.scope, 3,
                                      config_fingerprint=current, deadline_at=deadline)

    # -- task execution --------------------------------------------------
    def run(self, task_id: str) -> None:
        owner = uuid.uuid4().hex
        now = time.time()
        current = self.store.get_task(task_id)
        if not current:
            return
        deadline = now + self.task_deadline_seconds if not current.deadline_at else 0.0
        if not self.store.acquire_task(task_id, owner, now, now + self.lease_seconds,
                                       deadline_at=deadline):
            return
        task = self.store.get_task(task_id)
        if not task:
            return
        checkpoint = dict(task.checkpoint or {})
        checkpoint.setdefault("phase", "inventory")
        checkpoint.setdefault("observations", [])
        checkpoint.setdefault("model_calls", 0)
        checkpoint.setdefault("model_attempts", 0)
        try:
            self._execute(task, owner, checkpoint)
        except ConfigChanged as exc:
            latest = self.store.get_task(task_id)
            paused = dict(latest.checkpoint or {}) if latest else checkpoint
            self.store.pause_for_config(task_id, owner, paused, str(exc))
        except (BudgetExceeded, DeadlineExceeded) as exc:
            self.store.fail_task(task_id, owner, str(exc))
        except Exception as exc:
            if self.store.task_cancelled(task_id):
                self.store.cancel_task(task_id)
            else:
                if isinstance(exc, (ModelFailure, ValidationFailure, ToolExecutionError, TaskConflict)):
                    message = str(exc)
                else:
                    message = f"{type(exc).__name__}: {exc}"
                self.store.fail_task(task_id, owner, message)

    def _check_cancel(self, task_id: str) -> None:
        if self.store.task_cancelled(task_id):
            raise TaskConflict("任务已取消")

    def _call(self, task: TaskRecord, owner: str, checkpoint: dict, capability: str, context: dict) -> dict:
        now = time.time()
        if task.deadline_at and now >= task.deadline_at:
            raise DeadlineExceeded("任务总截止时间已到，未发出新的模型请求")
        config_record, config_fingerprint = self._config_snapshot()
        if not task.config_fingerprint or task.config_fingerprint != config_fingerprint:
            raise ConfigChanged("模型配置已变化；任务已停在待重新确认，未向新配置发送任何内容")
        self._check_cancel(task.id)
        if not self.store.holds_lease(task.id, owner, now):
            raise TaskConflict("任务租约已失效，停止外部调用")
        lease_until = now + self.lease_seconds
        if task.deadline_at:
            lease_until = min(lease_until, task.deadline_at)
        if not self.store.renew_lease(task.id, owner, now, lease_until):
            raise TaskConflict("任务租约无法续期，停止外部调用")
        if not self.store.reserve_model_attempt(task.id, owner, now, self.max_model_calls):
            raise BudgetExceeded("模型调用预算或总截止时间已到，未发出新的模型请求")
        started = time.monotonic()
        try:
            config = self._model_config(config_record)
            response = self.model.respond(capability, context, config)
        except Exception as exc:
            elapsed = int((time.monotonic() - started) * 1000)
            self.store.record_model_call(task.id, capability, context, {}, elapsed,
                                         error=f"{type(exc).__name__}: {exc}", success=False)
            raise
        elapsed = int((time.monotonic() - started) * 1000)
        self.store.record_model_call(task.id, capability, context, response, elapsed, success=True)
        self.store.mark_model_success(task.id, owner)
        checkpoint["model_calls"] = int(checkpoint.get("model_calls", 0)) + 1
        checkpoint["model_attempts"] = int(checkpoint.get("model_attempts", 0)) + 1
        return response

    def _inventory(self, task: TaskRecord) -> dict:
        scope = set(task.scope)
        modules = []
        for file in self.store.list_files(task.snapshot_id):
            if file.id not in scope:
                continue
            modules.append({
                "file_id": file.id,
                "path": file.path,
                "module_name": file.module_name,
                "line_count": file.line_count,
                "error": file.error,
                "symbols": list(file.symbols),
            })
            if len(modules) >= 120:
                break
        return {"modules": modules, "scope_count": len(scope), "truncated": len(modules) >= 120}

    def _execute_tool(self, task: TaskRecord, action: str, args: dict) -> dict:
        scope = set(task.scope)
        files = [item for item in self.store.list_files(task.snapshot_id) if item.id in scope]
        by_id = {item.id: item for item in files}
        if action == "list_modules":
            prefix = str(args.get("prefix", ""))
            return {"modules": [module for module in self._inventory(task)["modules"]
                                if not prefix or module["path"].startswith(prefix)]}
        if action == "read_excerpt":
            file = by_id.get(str(args.get("file_id", "")))
            if not file:
                raise ToolExecutionError("read_excerpt 只允许当前快照和已选范围")
            try:
                start = max(1, int(args.get("start_line", 1)))
                end = min(file.line_count, int(args.get("end_line", start + 39)))
            except (TypeError, ValueError) as exc:
                raise ToolExecutionError("read_excerpt 行号无效") from exc
            if end < start or end - start > 80:
                raise ToolExecutionError("read_excerpt 最多读取 80 行且结束行不能小于开始行")
            lines = file.text.splitlines()
            return {"file_id": file.id, "path": file.path, "sha256": file.sha256, "start_line": start,
                    "end_line": end, "text": "\n".join(lines[start - 1:end])}
        if action == "module_neighbors":
            file = by_id.get(str(args.get("module_id", "")))
            if not file:
                raise ToolExecutionError("module_neighbors 只允许当前快照和已选范围")
            edges = self.store.list_edges(task.snapshot_id)
            related = [{"source": edge.source_path, "target": edge.target_path, "line": edge.line,
                        "evidence_kind": edge.evidence_kind}
                       for edge in edges if file.path in {edge.source_path, edge.target_path}]
            return {"module": file.path, "edges": related[:80]}
        if action == "find_symbols":
            query = str(args.get("query", "")).casefold().strip()
            if not query:
                raise ToolExecutionError("find_symbols 需要查询词")
            hits = []
            for file in files:
                for symbol in file.symbols:
                    if query in str(symbol.get("name", "")).casefold():
                        hits.append({"file_id": file.id, "path": file.path, **symbol})
            return {"query": query, "hits": hits[:80]}
        if action == "resolve_reference":
            file = by_id.get(str(args.get("file_id", "")))
            if not file:
                return {"resolved": False, "reason": "引用文件不在当前快照的已选范围内"}
            expected_sha = str(args.get("sha256", ""))
            try:
                start = max(1, int(args.get("start_line", 1) or 1))
                end = min(file.line_count, int(args.get("end_line", start) or start))
            except (TypeError, ValueError) as exc:
                raise ToolExecutionError("resolve_reference 行号无效") from exc
            hash_matches = not expected_sha or expected_sha == file.sha256
            line_matches = start <= end <= file.line_count
            return {"resolved": hash_matches and line_matches, "file_id": file.id, "path": file.path,
                    "current_sha256": file.sha256, "line_count": file.line_count,
                    "hash_matches": hash_matches, "line_matches": line_matches}
        if action == "finish":
            return {"reason": str(args.get("reason", ""))[:500]}
        raise ToolExecutionError(f"未登记的工具：{action}")

    @staticmethod
    def _empty_result(result: dict) -> bool:
        if not isinstance(result, dict):
            return False
        meaningful = []
        for key, value in result.items():
            if key in {"reason", "query", "module", "path", "file_id"}:
                continue
            meaningful.append(value)
        return bool(meaningful) and all(value in (None, "", 0, False, [], {}, ()) for value in meaningful)

    def _plan_and_tool(self, task: TaskRecord, owner: str, checkpoint: dict, *,
                       extra: dict, stage: str, max_rounds: int = 2) -> tuple[str, dict]:
        for round_number in range(max_rounds):
            context = {"goal": task.goal, "observations": checkpoint["observations"], **extra}
            plan = self._call(task, owner, checkpoint, "plan", context)
            action = str(plan.get("action", ""))
            args = plan.get("args", {}) if isinstance(plan.get("args", {}), dict) else {}
            if action == "finish":
                checkpoint["finish_reason"] = args.get("reason", plan.get("reason", ""))
                return "finish", {}
            try:
                result = self._execute_tool(task, action, args)
            except ToolExecutionError as exc:
                checkpoint["observations"].append({
                    "tool": action, "args": args, "ok": False, "source": "tool",
                    "reason": plan.get("reason", ""), "error": str(exc),
                })
                checkpoint["stage"] = stage
                self.store.save_checkpoint(task.id, owner, checkpoint.get("phase", "tool"), checkpoint)
                if round_number + 1 >= max_rounds:
                    raise
                continue
            empty = self._empty_result(result)
            checkpoint["observations"].append({
                "tool": action, "args": args, "ok": True, "source": "tool", "empty": empty,
                "reason": plan.get("reason", ""), "result": result,
            })
            if empty and round_number + 1 < max_rounds:
                checkpoint["stage"] = stage
                self.store.save_checkpoint(task.id, owner, checkpoint.get("phase", "tool"), checkpoint)
                continue
            return "tool", result
        return "empty", {}

    def _execute(self, task: TaskRecord, owner: str, checkpoint: dict) -> None:
        if task.result_guide_id:
            if self.store.get_guide(task.result_guide_id):
                self.store.complete_task(task.id, owner, task.result_guide_id)
                return
        existing = self.store.get_guide_for_task(task.id)
        if existing:
            checkpoint["phase"] = "done"
            checkpoint["guide_id"] = existing.id
            checkpoint["stage"] = "指南已保存"
            self.store.save_checkpoint(task.id, owner, "completed", checkpoint)
            self.store.complete_task(task.id, owner, existing.id)
            return
        if checkpoint.get("phase") == "done":
            raise TaskConflict("任务检查点为完成，但指南记录缺失；未自动重生成，请人工核对")

        phase = checkpoint.get("phase", "inventory")
        if phase == "inventory":
            self._plan_and_tool(
                task, owner, checkpoint, extra={"inventory": checkpoint.get("inventory", {})},
                stage="读取模块清单", max_rounds=2)
            checkpoint["phase"] = "judge"
            checkpoint["stage"] = "整理模块清单"
            self.store.save_checkpoint(task.id, owner, "judge", checkpoint)
        if checkpoint.get("phase") == "judge":
            inventory = self._inventory(task)
            judge = self._call(task, owner, checkpoint, "judge",
                               {"goal": task.goal, "inventory": inventory})
            candidates = []
            for candidate in judge.get("candidates", [])[:4] if isinstance(judge.get("candidates", []), list) else []:
                path = str(candidate.get("path", ""))
                file = next((item for item in self.store.list_files(task.snapshot_id)
                             if item.id == str(candidate.get("file_id", "")) and item.id in set(task.scope)), None)
                if not file or file.path != path:
                    continue
                try:
                    start = max(1, int(candidate.get("start_line", 1)))
                    end = min(file.line_count, int(candidate.get("end_line", start)))
                except (TypeError, ValueError):
                    continue
                if end >= start:
                    candidates.append({**candidate, "file_id": file.id, "path": file.path,
                                       "start_line": start, "end_line": end, "sha256": file.sha256})
            checkpoint["judge"] = {"candidates": candidates, "unknowns": judge.get("unknowns", [])[:8]}
            checkpoint["phase"] = "read"
            checkpoint["stage"] = "判断入口候选"
            self.store.save_checkpoint(task.id, owner, "read", checkpoint)
        if checkpoint.get("phase") == "read":
            self._plan_and_tool(
                task, owner, checkpoint, extra={"judge": checkpoint.get("judge", {})},
                stage="读取源码依据", max_rounds=3)
            checkpoint["phase"] = "explain"
            checkpoint["stage"] = "读取源码依据"
            self.store.save_checkpoint(task.id, owner, "explain", checkpoint)
        if checkpoint.get("phase") == "explain":
            explanation = self._call(task, owner, checkpoint, "explain",
                                     {"goal": task.goal, "observations": checkpoint["observations"],
                                      "judge": checkpoint.get("judge", {})})
            valid_entries = []
            files = {item.path: item for item in self.store.list_files(task.snapshot_id)
                     if item.id in set(task.scope)}
            for entry in explanation.get("entries", [])[:6] if isinstance(explanation.get("entries", []), list) else []:
                file = files.get(str(entry.get("path", "")))
                if not file:
                    continue
                try:
                    start = max(1, int(entry.get("start_line", 1)))
                    end = min(file.line_count, int(entry.get("end_line", start)))
                except (TypeError, ValueError):
                    continue
                if end >= start:
                    valid_entries.append({**entry, "start_line": start, "end_line": end, "sha256": file.sha256})
            checkpoint["explanation"] = {**explanation, "entries": valid_entries,
                                         "gaps": explanation.get("gaps", [])[:8]}
            checkpoint["phase"] = "post"
            checkpoint["stage"] = "解释依据与缺口"
            self.store.save_checkpoint(task.id, owner, "post", checkpoint)
        if checkpoint.get("phase") == "post":
            if int(checkpoint.get("post_round", 0)) >= 1:
                checkpoint["phase"] = "generate"
            else:
                self._plan_and_tool(
                    task, owner, checkpoint,
                    extra={"judge": checkpoint.get("judge", {}),
                           "explanation": checkpoint.get("explanation", {})},
                    stage="规划下一步", max_rounds=2)
                checkpoint["post_round"] = int(checkpoint.get("post_round", 0)) + 1
                checkpoint["phase"] = "generate"
                checkpoint["stage"] = "规划下一步"
                self.store.save_checkpoint(task.id, owner, "generate", checkpoint)
        if checkpoint.get("phase") == "generate":
            draft = self._call(task, owner, checkpoint, "generate",
                               {"goal": task.goal, "observations": checkpoint["observations"],
                                "judge": checkpoint.get("judge", {}),
                                "explanation": checkpoint.get("explanation", {})})
            read_windows = [
                item["result"] for item in checkpoint["observations"]
                if item.get("tool") == "read_excerpt" and item.get("ok") and isinstance(item.get("result"), dict)
            ]
            sections = self.guides.normalize_sections(
                task.snapshot_id, draft.get("sections", []), scope=set(task.scope),
                read_windows=read_windows, require_read=True)
            existing = self.store.get_guide_for_task(task.id)
            guide = existing or self.store.create_guide(
                task.snapshot_id, task.id, str(draft.get("title", "仓库改动入口指南")), task.goal, sections)
            checkpoint["phase"] = "done"
            checkpoint["guide_id"] = guide.id
            checkpoint["stage"] = "指南已保存"
            self.store.save_checkpoint(task.id, owner, "completed", checkpoint)
            self.store.complete_task(task.id, owner, guide.id)

    # -- routes helpers --------------------------------------------------
    def cancel(self, task_id: str) -> None:
        if not self.store.get_task(task_id):
            raise NotFound("任务不存在")
        self.store.request_cancel(task_id)

    def resume(self, task_id: str) -> bool:
        task = self.store.get_task(task_id)
        if not task:
            raise NotFound("任务不存在")
        if self.needs_reconfirmation(task):
            raise ConfigChanged("模型配置已变化，先重新确认目的地、模型、来源和范围")
        now = time.time()
        return self.store.prepare_resume(task_id, now, now + self.task_deadline_seconds)

    @staticmethod
    def public_task(task: TaskRecord) -> dict:
        return asdict(task)
