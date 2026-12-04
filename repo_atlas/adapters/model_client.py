"""Registered model adapters. No model receives unrestricted repository access."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import httpx

from repo_atlas.domain.errors import ModelFailure
from repo_atlas.ports.models import ModelConfig, ModelPort

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
PROMPT_FILES = {
    "plan": "planner.md",
    "judge": "judge.md",
    "explain": "explain.md",
    "generate": "generate.md",
}


def _prompt(capability: str) -> str:
    filename = PROMPT_FILES.get(capability)
    if not filename:
        raise ModelFailure(f"未登记的模型能力：{capability}")
    path = PROMPTS / filename
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ModelFailure(f"模型提示词缺失：{filename}") from exc


def _json_object(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ModelFailure("模型没有返回 JSON 对象")
    try:
        value = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ModelFailure(f"模型 JSON 无法解析：{exc.msg}") from exc
    if not isinstance(value, dict):
        raise ModelFailure("模型 JSON 顶层必须是对象")
    return value


class OpenAICompatibleModel:
    """Minimal chat-completions adapter; the key is only held in memory."""

    def respond(self, capability: str, context: dict, config: ModelConfig) -> dict:
        if not config.base_url or not config.model or not config.key:
            raise ModelFailure("尚未配置完整的模型地址、模型名和 Key")
        system = _prompt(capability)
        user = json.dumps({"capability": capability, "context": context}, ensure_ascii=False, default=str)
        try:
            response = httpx.post(
                f"{config.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {config.key}", "Content-Type": "application/json"},
                json={
                    "model": config.model,
                    "temperature": 0.1,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                },
                timeout=45.0,
            )
        except httpx.HTTPError as exc:
            raise ModelFailure(f"模型连接失败：{type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ModelFailure(f"模型返回 HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelFailure("模型响应缺少 choices[0].message.content") from exc
        return _json_object(content)


class MockModel:
    """Deterministic CI decision maker; it reacts to actual tool observations."""

    def __init__(self, fail_capability: str = "", delay_seconds: float = 0.0) -> None:
        self.fail_capability = fail_capability
        self.delay_seconds = delay_seconds
        self.failed = False

    def respond(self, capability: str, context: dict, config: ModelConfig) -> dict:
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if self.fail_capability == capability and not self.failed:
            self.failed = True
            raise ModelFailure(f"模拟 {capability} 供应商超时")
        if capability == "plan":
            return self._plan(context)
        if capability == "judge":
            return self._judge(context)
        if capability == "explain":
            return self._explain(context)
        if capability == "generate":
            return self._generate(context)
        raise ModelFailure(f"未知能力：{capability}")

    def _modules(self, context: dict) -> list[dict]:
        return context.get("inventory", {}).get("modules", [])

    def _read_observations(self, context: dict) -> list[dict]:
        reads = []
        for item in context.get("observations", []):
            if item.get("tool") == "read_excerpt" and item.get("ok"):
                reads.append(item.get("result", {}))
        return reads

    def _plan(self, context: dict) -> dict:
        observations = context.get("observations", [])
        has_inventory = any(item.get("tool") == "list_modules" and item.get("ok") and not item.get("empty")
                            for item in observations)
        if not has_inventory:
            return {"action": "list_modules", "args": {"prefix": ""}, "reason": "先读取有界模块清单"}
        reads = self._read_observations(context)
        candidates = context.get("judge", {}).get("candidates", [])
        failed_read = any(item.get("tool") == "read_excerpt" and not item.get("ok") for item in observations)
        if candidates and failed_read and not reads:
            return {"action": "find_symbols", "args": {"query": "cancel"},
                    "reason": "上一条读取被工具拒绝，改用符号检索定位可读入口"}
        if candidates and not reads:
            candidate = candidates[0]
            return {
                "action": "read_excerpt",
                "args": {
                    "file_id": candidate.get("file_id", ""),
                    "start_line": candidate.get("start_line", 1),
                    "end_line": candidate.get("end_line", 40),
                },
                "reason": "判断层给出的首个候选需要原文核对",
            }
        return {"action": "finish", "args": {"reason": "已有模块清单与源码证据，可以生成指南"}, "reason": "进入指南生成"}

    def _judge(self, context: dict) -> dict:
        modules = self._modules(context)
        goal = context.get("goal", "").lower()
        aliases = {
            "订单": "order",
            "取消": "cancel",
            "库存": "inventory",
            "支付": "payment",
            "用户": "user",
            "auth": "auth",
        }
        tokens = [word for word in re.findall(r"[a-z0-9_]+", goal) if len(word) > 2]
        tokens.extend(value for key, value in aliases.items() if key in goal)
        scored: list[tuple[int, dict]] = []
        for module in modules:
            haystack = f"{module.get('path', '')} {module.get('module_name', '')}".lower()
            score = sum(3 for token in tokens if token in haystack)
            score += min(len(module.get("symbols", [])), 3)
            scored.append((score, module))
        scored.sort(key=lambda item: (-item[0], item[1].get("path", "")))
        chosen = scored[:2]
        candidates = []
        for priority, (_, module) in enumerate(chosen, start=1):
            symbols = module.get("symbols", [])
            start = int(symbols[0].get("line", 1)) if symbols else 1
            end = int(symbols[-1].get("end_line", start + 12)) if symbols else min(40, module.get("line_count", 40))
            candidates.append({
                "file_id": module["file_id"],
                "path": module["path"],
                "priority": priority,
                "reason": "路径或定义与目标词相近；需读原文确认静态入口，不把导入边当运行调用。",
                "start_line": max(1, start),
                "end_line": max(start, min(end, start + 80)),
            })
        return {"candidates": candidates, "unknowns": ["尚未执行目标仓库，运行时分支与动态导入未验证"]}

    def _explain(self, context: dict) -> dict:
        reads = self._read_observations(context)
        entries = []
        for read in reads[:3]:
            entries.append({
                "path": read.get("path", ""),
                "start_line": read.get("start_line", 1),
                "end_line": read.get("end_line", 1),
                "why": "该段原文包含候选定义或导入语句，可作为改动入口的静态依据。",
            })
        if entries:
            explanation = "候选入口按“目标词匹配 → 定义密度 → 实际原文”排序。读到的片段能支持入口位置，但导入关系只说明静态依赖，仍需运行测试确认调用路径。"
            gaps = ["没有运行目标仓库，无法证明分支实际执行", "外部依赖与动态导入保持未解析"]
        else:
            explanation = "没有取得可定位的源码片段，因此不能给出有依据的入口顺序。"
            gaps = ["缺少已读取的源码证据"]
        return {"explanation": explanation, "entries": entries, "gaps": gaps}

    def _generate(self, context: dict) -> dict:
        reads = self._read_observations(context)
        refs = [
            {"path": read.get("path", ""), "start_line": read.get("start_line", 1), "end_line": read.get("end_line", 1)}
            for read in reads[:3]
        ]
        candidates = context.get("judge", {}).get("candidates", [])
        order = " → ".join(f"{c.get('path')}:{c.get('start_line')}" for c in candidates) or "尚未形成入口顺序"
        first = reads[0] if reads else {}
        return {
            "title": "订单取消改动入口指南" if "订单" in context.get("goal", "") else "仓库改动入口指南",
            "sections": [
                {"heading": "目标与范围", "body": context.get("goal", ""), "refs": []},
                {"heading": "建议先读", "body": order, "refs": refs[:1]},
                {"heading": "模块责任", "body": "依据静态导入与定义位置整理；未读取的模块不推断职责。", "refs": refs[:2]},
                {"heading": "改动入口候选", "body": f"先从 {first.get('path', '候选文件')} 的第 {first.get('start_line', 1)} 行附近核对入口，再沿静态导入检查相邻模块。", "refs": refs[:2]},
                {"heading": "验证建议", "body": "补充目标行为的失败用例，覆盖取消成功、重复取消、已发货拒绝与权限边界；运行目标仓库自己的测试命令。", "refs": []},
                {"heading": "未知项", "body": "运行时调用链、动态导入、外部服务契约未验证；导入边不等于执行路径。", "refs": []},
            ],
        }


def build_model(mode: str) -> ModelPort:
    if mode == "mock":
        return MockModel()
    if mode == "mock_fail_once":
        return MockModel(fail_capability=os.environ.get("REPO_ATLAS_FAIL_CAPABILITY", "judge"))
    if mode == "mock_slow":
        return MockModel(delay_seconds=float(os.environ.get("REPO_ATLAS_MOCK_DELAY", "0.4")))
    return OpenAICompatibleModel()
