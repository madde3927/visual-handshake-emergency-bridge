import os
from pathlib import Path
from typing import Any

import httpx

from passability_prompt import build_passability_prompt, get_prompt_version
from providers.common import (
    encode_image_from_ref,
    parse_structured_response,
    strict_benchmark_parse_enabled,
)


class OpenAIPassabilityProvider:
    def __init__(self) -> None:
        self.base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self.api_key = os.getenv("OPENAI_API_KEY", "")
        self.model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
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
            prompt_text = build_passability_prompt(
                image_ref=image_ref,
                transition_id=transition_id,
                waypoint_context=waypoint_context,
            )
        except ValueError as exc:
            return {
                "predicted_passable": False,
                "provider": "remote_openai",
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

        if not self.api_key:
            return {
                "predicted_passable": False,
                "provider": "remote_openai",
                "provider_model": self.model,
                "prompt_version": prompt_version,
                "parse_status": "provider_error",
                "parse_fallback": False,
                "confidence": None,
                "reason": "provider_error: OPENAI_API_KEY is missing",
                "model_is_ai_generated": None,
                "model_is_passable": None,
                "model_is_transition_area": None,
                "model_blocker_type": None,
                "raw_response": {"error": "OPENAI_API_KEY is missing"},
            }

        content_array = [
            {
                "type": "input_text",
                "text": prompt_text,
            }
        ]

        encoded_image = encode_image_from_ref(image_ref)
        if encoded_image:
            ext = Path(image_ref).suffix.lower()
            mime_type = "image/png" if ext == ".png" else "image/jpeg"
            content_array.append(
                {
                    "type": "input_image",
                    "image_url": f"data:{mime_type};base64,{encoded_image}",
                }
            )

        payload = {
            "model": self.model,
            "input": [
                {
                    "role": "user",
                    "content": content_array,
                }
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.http_timeout_seconds) as client:
                response = await client.post(
                    f"{self.base_url}/responses",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                raw = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            return {
                "predicted_passable": False,
                "provider": "remote_openai",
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

        output_text = ""
        for item in raw.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    output_text += content.get("text", "")

        response_text = output_text.strip()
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
            "provider": "remote_openai",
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
