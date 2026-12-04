from __future__ import annotations

import pytest

from repo_atlas.adapters.model_client import PROMPT_FILES, PROMPTS, OpenAICompatibleModel
from repo_atlas.domain.errors import ModelFailure
from repo_atlas.ports.models import ModelConfig


def test_openai_adapter_loads_each_registered_prompt_and_posts_chat_completions(monkeypatch):
    captured = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": '{"ok": true, "capability": "test"}'}}]}

    def fake_post(url, headers, json, timeout):
        captured.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return FakeResponse()

    monkeypatch.setattr("httpx.post", fake_post)
    model = OpenAICompatibleModel()
    config = ModelConfig("https://model.example/v1", "demo-model", "secret-key")
    for capability in ("plan", "judge", "explain", "generate"):
        result = model.respond(capability, {"capability": capability}, config)
        assert result["ok"] is True
        sent = captured[-1]
        assert sent["url"] == "https://model.example/v1/chat/completions"
        assert sent["headers"]["Authorization"] == "Bearer secret-key"
        assert sent["json"]["model"] == "demo-model"
        expected = (PROMPTS / PROMPT_FILES[capability]).read_text(encoding="utf-8")
        assert sent["json"]["messages"][0]["content"] == expected
        assert capability in sent["json"]["messages"][1]["content"]


def test_openai_adapter_rejects_unknown_capability_before_http(monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("HTTP must not be called for an unknown capability")

    monkeypatch.setattr("httpx.post", fail_if_called)
    model = OpenAICompatibleModel()
    with pytest.raises(ModelFailure, match="未登记的模型能力"):
        model.respond("unknown", {}, ModelConfig("https://model.example/v1", "demo", "key"))


def test_openai_adapter_turns_http_error_into_readable_model_failure(monkeypatch):
    class FakeResponse:
        status_code = 502

        def json(self):
            return {}

    monkeypatch.setattr("httpx.post", lambda *args, **kwargs: FakeResponse())
    model = OpenAICompatibleModel()
    with pytest.raises(ModelFailure, match="HTTP 502"):
        model.respond("plan", {}, ModelConfig("https://model.example/v1", "demo", "key"))
