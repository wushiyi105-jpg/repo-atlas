"""Local OpenAI-compatible stub for CI evidence; it computes responses from observations."""

from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from repo_atlas.adapters.model_client import MockModel
from repo_atlas.ports.models import ModelConfig

app = FastAPI(title="Repo Atlas CI model stub")
MODEL = MockModel()


@app.post("/v1/chat/completions")
async def chat_completions(request: Request) -> JSONResponse:
    body = await request.json()
    messages = body.get("messages", [])
    if len(messages) < 2:
        return JSONResponse({"error": {"message": "messages missing"}}, status_code=400)
    try:
        payload = json.loads(messages[1].get("content", "{}"))
        capability = str(payload["capability"])
        context = payload.get("context", {})
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return JSONResponse({"error": {"message": "user payload must be JSON"}}, status_code=400)
    decision = MODEL.respond(capability, context, ModelConfig("stub://local", "stub-decision", "not-a-real-key"))
    return JSONResponse({
        "id": "chatcmpl-repo-atlas-stub",
        "object": "chat.completion",
        "model": body.get("model", "stub-decision"),
        "choices": [{"index": 0, "message": {"role": "assistant",
                                             "content": json.dumps(decision, ensure_ascii=False)},
                     "finish_reason": "stop"}],
    })
