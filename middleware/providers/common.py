"""Shared helpers for passability provider adapters."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any


def parse_bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "y", "on"}:
        return True
    if lowered in {"0", "false", "no", "n", "off"}:
        return False
    return default


def strict_benchmark_parse_enabled() -> bool:
    benchmark_mode = parse_bool_env("ORCHESTRATOR_BENCHMARK_MODE", False)
    allow_heuristic_fallback = parse_bool_env(
        "ALLOW_HEURISTIC_PARSE_FALLBACK",
        False,
    )
    return benchmark_mode and not allow_heuristic_fallback


def parse_structured_response(response_text: str) -> dict[str, Any] | None:
    if not response_text:
        return None

    candidates: list[str] = [response_text]
    json_block_match = re.search(r"\{[\s\S]*\}", response_text)
    if json_block_match:
        candidates.append(json_block_match.group(0))

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue

        if not isinstance(parsed, dict):
            continue

        predicted = parsed.get("predicted_passable")
        if not isinstance(predicted, bool):
            predicted = parsed.get("is_passable")
        if not isinstance(predicted, bool):
            continue

        confidence = parsed.get("confidence")
        if isinstance(confidence, (int, float)):
            confidence_value: float | None = float(confidence)
        else:
            confidence_value = None

        reason = parsed.get("reason")
        if not isinstance(reason, str):
            reasoning = parsed.get("reasoning")
            reason = reasoning if isinstance(reasoning, str) else None

        model_is_passable = parsed.get("is_passable")
        if not isinstance(model_is_passable, bool):
            model_is_passable = predicted

        model_is_transition_area = parsed.get("is_transition_area")
        if not isinstance(model_is_transition_area, bool):
            model_is_transition_area = None

        model_blocker_type = parsed.get("blocker_type")
        if not isinstance(model_blocker_type, str):
            model_blocker_type = None

        model_is_ai_generated = parsed.get("is_ai_generated")
        if not isinstance(model_is_ai_generated, bool):
            model_is_ai_generated = None

        return {
            "predicted_passable": predicted,
            "confidence": confidence_value,
            "reason": reason[:200] if reason else None,
            "model_is_ai_generated": model_is_ai_generated,
            "model_is_passable": model_is_passable,
            "model_is_transition_area": model_is_transition_area,
            "model_blocker_type": model_blocker_type,
            "json": parsed,
        }

    return None


def encode_image_from_ref(image_ref: str) -> str | None:
    if image_ref.startswith("mock_image://"):
        return None

    image_path = Path(image_ref)
    if not image_path.exists() or not image_path.is_file():
        return None

    return base64.b64encode(image_path.read_bytes()).decode("ascii")
