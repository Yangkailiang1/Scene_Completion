"""Scoped ecnu-max JSON helper and usage tracker for rr-single-v1."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
            from scene_completion.models.clients.model_client import SemanticClient
            from scene_completion.models.transport.http_transport import load_ecnu_env_file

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

        record = {
            "id": f"{stage}-{len(self.calls) + 1}",
            "stage": stage,
            "requested_model": self.model_name,
            "response_model": None,
            "status": "failed",
            "fallback": True,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        self.calls.append(record)
        try:
            response = self.client.post("/chat/completions", body)
            record["response_model"] = response.get("model")
            usage = response.get("usage") or {}
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                record[key] = int(usage.get(key) or 0)
            message = (response.get("choices") or [{}])[0].get("message") or {}
            parsed = _extract_json_object(message.get("content") or "")
            if not isinstance(parsed, dict):
                raise ValueError("响应必须是 JSON 对象")
            record.update(status="success", fallback=False)
            return parsed
        except Exception as exc:
            record["error_type"] = type(exc).__name__
            raise
        finally:
            record["duration_ms"] = int((time.monotonic() - started) * 1000)

    @property
    def last_call_id(self):
        return self.calls[-1]["id"] if self.calls else None

    def summary(self):
        return summarize_calls(self.calls)


def summarize_calls(calls):
    return {
        "mode": "ecnu-max" if calls else "rule-only",
        "model_calls": len(calls),
        "successful": sum(c.get("status", "success") == "success" for c in calls),
        "failed": sum(c.get("status") == "failed" for c in calls),
        "fallbacks": sum(bool(c.get("fallback")) for c in calls),
        "adopted": sum(bool(c.get("adopted_ids")) for c in calls),
        "requested_model": next(
            (c.get("requested_model") for c in calls if c.get("requested_model")), None
        ),
        "response_models": sorted({c["response_model"] for c in calls if c.get("response_model")}),
        **{
            k: sum(c.get(k, 0) for c in calls)
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        },
        "calls": list(calls),
    }
