"""Model boundary used by application services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    model: str
    key: str


class ModelPort(Protocol):
    def respond(self, capability: str, context: dict, config: ModelConfig) -> dict: ...
