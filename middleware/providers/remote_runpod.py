import os
from typing import Any

import httpx

from passability_prompt import build_passability_prompt, get_prompt_version
from providers.common import (
    encode_image_from_ref,
    parse_structured_response,
    strict_benchmark_parse_enabled,
)


class RunPodPassabilityProvider:
    def __init__(self) -> None:
        self.base_url = os.getenv("RUNPOD_BASE_URL", "").strip()
        self.pod_id = os.getenv("RUNPOD_POD_ID", "").strip()
        self.api_key = os.getenv("RUNPOD_API_KEY", "").strip()
        self.model = os.getenv("RUNPOD_MODEL", "qwen3-vl:8b")
        self.http_timeout_seconds = float(
            os.getenv("ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS", "3600")
        )

    async def verify_transition(
        self,
        image_ref: str,
        transition_id: str | None,
        waypoint_context: str | None,
    ) -> dict[str, Any]:
        strict_parse_mode = strict_benchmark_parse_enabled()

        try:
            prompt_version = get_prompt_version()
            prompt = build_passability_prompt(
                image_ref=image_ref,
                transition_id=transition_id,
                waypoint_context=waypoint_context,
            )
        except ValueError as exc:
            return {
                "predicted_passable": False,
                "provider": "remote_runpod",
                "provider_model": self.model,
                "prompt_version": os.getenv("PROMPT_VERSION", "").strip() or "v9",
                "parse_status": "configuration_error",
                "parse_fallback": False,
                "confidence": None,
                "reason": f"configuration_error: {exc}",
                "model_is_ai_generated": None,
                "model_is_passable": None,
                "model_is_transition_area": None,
                "model_blocker_type": None,
                "raw_response": {"error": str(exc)},
            }

        endpoint = self._resolve_endpoint()
        if not endpoint:
            return {
                "predicted_passable": False,
                "provider": "remote_runpod",
                "provider_model": self.model,
                "prompt_version": prompt_version,
                "parse_status": "provider_error",
                "parse_fallback": False,
                "confidence": None,
                "reason": "provider_error: RUNPOD_BASE_URL or RUNPOD_POD_ID is missing",
                "model_is_ai_generated": None,
                "model_is_passable": None,
                "model_is_transition_area": None,
                "model_blocker_type": None,
                "raw_response": {"error": "RUNPOD_BASE_URL or RUNPOD_POD_ID is missing"},
            }

        if not self.api_key:
            return {
                "predicted_passable": False,
                "provider": "remote_runpod",
                "provider_model": self.model,
                "prompt_version": prompt_version,
                "parse_status": "provider_error",
                "parse_fallback": False,
                "confidence": None,
                "reason": "provider_error: RUNPOD_API_KEY is missing",
                "model_is_ai_generated": None,
                "model_is_passable": None,
                "model_is_transition_area": None,
                "model_blocker_type": None,
                "raw_response": {"error": "RUNPOD_API_KEY is missing"},
            }

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }

        encoded_image = encode_image_from_ref(image_ref)
        if encoded_image:
            payload["images"] = [encoded_image]

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.http_timeout_seconds) as client:
                response = await client.post(endpoint, json=payload, headers=headers)
                response.raise_for_status()
                raw = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            return {
                "predicted_passable": False,
                "provider": "remote_runpod",
                "provider_model": self.model,
                "prompt_version": prompt_version,
                "parse_status": "provider_error",
                "parse_fallback": False,
                "confidence": None,
                "reason": f"provider_error: {exc}",
                "model_is_ai_generated": None,
                "model_is_passable": None,
                "model_is_transition_area": None,
                "model_blocker_type": None,
                "raw_response": {"error": str(exc)},
            }

        response_text = str(raw.get("response", "")).strip()
        parsed = parse_structured_response(response_text)

        model_is_ai_generated = None
        model_is_passable = None
        model_is_transition_area = None
        model_blocker_type = None
        parse_status = "ok_structured_json"
        parse_fallback = False

        if parsed is not None:
            predicted_passable = parsed["predicted_passable"]
            confidence = parsed.get("confidence")
            reason = parsed.get("reason")
            model_is_ai_generated = parsed.get("model_is_ai_generated")
            model_is_passable = parsed.get("model_is_passable")
            model_is_transition_area = parsed.get("model_is_transition_area")
            model_blocker_type = parsed.get("model_blocker_type")
        else:
            parse_fallback = True
            if strict_parse_mode:
                predicted_passable = False
                confidence = None
                reason = "strict_parse_error: non_json_or_invalid_response"
                parse_status = "fail_safe_parse_error"
            else:
                text_upper = response_text.upper()
                predicted_passable = "NOT_PASSABLE" not in text_upper
                confidence = None
                reason = response_text[:200] if response_text else None
                parse_status = "heuristic_text_fallback"

        if model_is_passable is None and isinstance(predicted_passable, bool):
            model_is_passable = predicted_passable

        return {
            "predicted_passable": predicted_passable,
            "provider": "remote_runpod",
            "provider_model": self.model,
            "prompt_version": prompt_version,
            "parse_status": parse_status,
            "parse_fallback": parse_fallback,
            "confidence": confidence,
            "reason": reason,
            "model_is_ai_generated": model_is_ai_generated,
            "model_is_passable": model_is_passable,
            "model_is_transition_area": model_is_transition_area,
            "model_blocker_type": model_blocker_type,
            "raw_response": {
                **raw,
            },
        }

    def _resolve_endpoint(self) -> str | None:
        base = self.base_url
        if not base and self.pod_id:
            base = f"https://{self.pod_id}-11434.proxy.runpod.net"
        if not base:
            return None
        if base.endswith("/api/generate"):
            return base
        return base.rstrip("/") + "/api/generate"
