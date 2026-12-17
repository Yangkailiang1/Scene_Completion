"""Scoped ecnu-max JSON helper and usage tracker for rr-single-v1."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scene_completion.models.clients.model_client import SemanticClient
from scene_completion.models.transport.http_transport import load_ecnu_env_file

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = text.strip()
    if raw.startswith("{"):
        return json.loads(raw)
    match = _JSON_FENCE_RE.search(raw)
    if match:
        return json.loads(match.group(1).strip())
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        return json.loads(raw[start : end + 1])
    raise ValueError("Model response did not contain a valid JSON object")


@dataclass
class EcnuJsonRunner:
    """Thin wrapper over SemanticClient tracking real model identity and token usage."""

    model_name: str = "ecnu-max"
    env_file: Path | None = None
    max_tokens: int = 8192
    timeout_seconds: float = 120.0
    client: Any = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.client is None:
            if self.env_file and Path(self.env_file).exists():
                load_ecnu_env_file(self.env_file)
            model = self.model_name or os.environ.get("ECNU_MAX_MODEL") or "ecnu-max"
            self.model_name = model
            config = {
                "agent_model": model,
                "max_tokens": self.max_tokens,
                "timeout_seconds": self.timeout_seconds,
                "max_retries": 1,
                "max_concurrency": 1,
            }
            self.client = SemanticClient(config)

    def ask_json(
        self,
        stage: str,
        system_prompt: str,
        user_payload: dict[str, Any],
        *,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        body = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            "temperature": 0.0,
            "max_tokens": max_tokens or self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        response = self.client.post("/chat/completions", body)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        message = (response.get("choices") or [{}])[0].get("message") or {}
        content = message.get("content") or ""
        parsed = _extract_json_object(content)
        usage = response.get("usage") or {}
        self.calls.append(
            {
                "stage": stage,
                "requested_model": self.model_name,
                "response_model": response.get("model") or self.model_name,
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(usage.get("completion_tokens") or 0),
                "total_tokens": int(usage.get("total_tokens") or 0),
                "duration_ms": elapsed_ms,
            }
        )
        return parsed

    def summary(self) -> dict[str, Any]:
        return {
            "mode": "ecnu-max" if self.calls else "rule-only",
            "model_calls": len(self.calls),
            "requested_model": self.model_name if self.calls else None,
            "response_models": sorted({c["response_model"] for c in self.calls}),
            "prompt_tokens": sum(c["prompt_tokens"] for c in self.calls),
            "completion_tokens": sum(c["completion_tokens"] for c in self.calls),
            "total_tokens": sum(c["total_tokens"] for c in self.calls),
            "calls": list(self.calls),
        }
