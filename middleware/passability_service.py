"""Provider-mode normalization and passability-provider dispatch."""

import os
from typing import Any

from providers.local_ollama import OllamaPassabilityProvider
from providers.remote_openai import OpenAIPassabilityProvider
from providers.remote_runpod import RunPodPassabilityProvider


def normalize_provider_mode(value: str | None) -> str:
    if not value:
        return "local_ollama"
    lowered = value.strip().lower()
    if lowered == "local":
        return "local_ollama"
    if lowered == "remote":
        return "remote_openai"
    return lowered


class PassabilityService:
    def __init__(self) -> None:
        raw_mode = os.getenv("VLM_PROVIDER", "local_ollama")
        self.provider_mode = normalize_provider_mode(raw_mode)
        self.provider = self._create_provider(self.provider_mode)

    def _create_provider(self, provider_mode: str):
        if provider_mode == "local_ollama":
            return OllamaPassabilityProvider()
        if provider_mode == "remote_openai":
            return OpenAIPassabilityProvider()
        if provider_mode == "remote_runpod":
            return RunPodPassabilityProvider()
        raise ValueError(
            "Invalid VLM_PROVIDER='{mode}'. Use one of: local_ollama, remote_openai, remote_runpod."
            .format(mode=provider_mode)
        )

    async def verify_transition(
        self,
        image_ref: str,
        transition_id: str | None,
        waypoint_context: str | None,
    ) -> dict[str, Any]:
        return await self.provider.verify_transition(
            image_ref=image_ref,
            transition_id=transition_id,
            waypoint_context=waypoint_context,
        )
