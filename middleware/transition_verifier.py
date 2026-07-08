"""Passability-provider execution with timeout and retry handling."""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class TransitionRetryConfig:
    """Retry and timeout settings for one transition verification."""

    timeout_seconds: int
    retry_on_provider_timeout: bool
    retry_on_parse_error: bool
    retry_on_valid_prediction: bool
    max_provider_retries: int


class TransitionVerifier:
    """Runs passability checks with the benchmark retry policy."""

    def __init__(
        self,
        passability_service: Any,
        emit_benchmark_event: Callable[..., None],
        record_retry_metrics: Callable[..., None],
        mark_transition_with_retry: Callable[[dict[str, Any]], None],
    ) -> None:
        self.passability_service = passability_service
        self._emit_benchmark_event = emit_benchmark_event
        self._record_retry_metrics = record_retry_metrics
        self._mark_transition_with_retry = mark_transition_with_retry

    def verify_with_retry(
        self,
        *,
        image_ref: str,
        check_target: str,
        waypoint_context: str,
        pending: dict[str, Any],
        config: TransitionRetryConfig,
    ) -> dict[str, Any]:
        while True:
            attempt_started = time.monotonic()
            attempt_timed_out = False
            try:
                verify_result = asyncio.run(
                    asyncio.wait_for(
                        self.passability_service.verify_transition(
                            image_ref=image_ref,
                            transition_id=check_target,
                            waypoint_context=waypoint_context,
                        ),
                        timeout=float(config.timeout_seconds),
                    )
                )
            except asyncio.TimeoutError:
                attempt_timed_out = True
                verify_result = self._make_provider_timeout_result(config.timeout_seconds)
            except Exception as exc:
                verify_result = self._make_provider_error_result(exc)

            attempt_latency_ms = int((time.monotonic() - attempt_started) * 1000)
            pending.setdefault("provider_attempt_latencies_ms", []).append(attempt_latency_ms)
            pending["provider_attempts"] = int(pending.get("provider_attempts", 0)) + 1

            if attempt_timed_out:
                pending["provider_timeout_count"] = int(
                    pending.get("provider_timeout_count", 0)
                ) + 1
                can_retry = (
                    config.retry_on_provider_timeout
                    and int(pending.get("provider_retry_count", 0))
                    < config.max_provider_retries
                )
                if can_retry:
                    pending["provider_retry_count"] = int(
                        pending.get("provider_retry_count", 0)
                    ) + 1
                    pending["provider_retry_reason"] = "provider_timeout"
                    self._record_retry_metrics(
                        retries_added=1,
                        timeouts_added=1,
                    )
                    self._mark_transition_with_retry(pending)
                    self._emit_benchmark_event(
                        "transition_check_retry",
                        event_index=pending.get("event_index"),
                        current_node=pending.get("current_node"),
                        next_node=pending.get("next_node"),
                        required_transition=check_target,
                        edge_key=pending.get("edge_key"),
                        provider_retry_count=int(pending.get("provider_retry_count", 0)),
                        provider_retry_reason=pending.get("provider_retry_reason"),
                        provider_timeout_count=int(pending.get("provider_timeout_count", 0)),
                        provider_attempts=int(pending.get("provider_attempts", 0)),
                        provider_attempt_latencies_ms=list(
                            pending.get("provider_attempt_latencies_ms", [])
                        ),
                        final_provider_status="provider_timeout",
                    )
                    continue

                pending["retry_exhausted"] = config.retry_on_provider_timeout
                pending["decision_from_retry"] = int(
                    pending.get("provider_retry_count", 0)
                ) > 0
                pending["final_provider_status"] = "provider_timeout"
                self._record_retry_metrics(
                    timeouts_added=1,
                    retry_exhausted=pending["retry_exhausted"],
                )
                return verify_result

            should_retry, retry_reason = self._should_retry_for_result(
                verify_result,
                config,
            )
            can_retry = (
                should_retry
                and int(pending.get("provider_retry_count", 0)) < config.max_provider_retries
            )
            if can_retry and retry_reason:
                pending["provider_retry_count"] = int(
                    pending.get("provider_retry_count", 0)
                ) + 1
                pending["provider_retry_reason"] = retry_reason
                self._record_retry_metrics(retries_added=1)
                self._mark_transition_with_retry(pending)
                self._emit_benchmark_event(
                    "transition_check_retry",
                    event_index=pending.get("event_index"),
                    current_node=pending.get("current_node"),
                    next_node=pending.get("next_node"),
                    required_transition=check_target,
                    edge_key=pending.get("edge_key"),
                    provider_retry_count=int(pending.get("provider_retry_count", 0)),
                    provider_retry_reason=pending.get("provider_retry_reason"),
                    provider_timeout_count=int(pending.get("provider_timeout_count", 0)),
                    provider_attempts=int(pending.get("provider_attempts", 0)),
                    provider_attempt_latencies_ms=list(
                        pending.get("provider_attempt_latencies_ms", [])
                    ),
                    final_provider_status=verify_result.get("parse_status"),
                )
                continue

            pending["retry_exhausted"] = bool(
                should_retry
                and int(pending.get("provider_retry_count", 0))
                >= config.max_provider_retries
            )
            pending["decision_from_retry"] = int(pending.get("provider_retry_count", 0)) > 0
            pending["final_provider_status"] = str(
                verify_result.get("parse_status")
                or pending.get("final_provider_status")
                or "unknown"
            )
            if pending["retry_exhausted"]:
                self._record_retry_metrics(retry_exhausted=True)
            return verify_result

    def _make_provider_timeout_result(self, timeout_s: int) -> dict[str, Any]:
        provider_mode = getattr(self.passability_service, "provider_mode", "unknown")
        prompt_version = os.getenv("PROMPT_VERSION", "").strip() or "unknown"
        return {
            "predicted_passable": False,
            "provider": provider_mode,
            "provider_model": "unknown",
            "prompt_version": prompt_version,
            "parse_status": "provider_timeout",
            "parse_fallback": False,
            "confidence": None,
            "reason": f"provider_timeout: exceeded transition decision timeout of {timeout_s}s",
            "model_is_ai_generated": None,
            "model_is_passable": None,
            "model_is_transition_area": None,
            "model_blocker_type": None,
            "raw_response": {"error": "provider_timeout"},
        }

    def _make_provider_error_result(self, error: Exception) -> dict[str, Any]:
        provider_mode = getattr(self.passability_service, "provider_mode", "unknown")
        prompt_version = os.getenv("PROMPT_VERSION", "").strip() or "unknown"
        return {
            "predicted_passable": False,
            "provider": provider_mode,
            "provider_model": "unknown",
            "prompt_version": prompt_version,
            "parse_status": "provider_error",
            "parse_fallback": False,
            "confidence": None,
            "reason": f"provider_error: {error}",
            "model_is_ai_generated": None,
            "model_is_passable": None,
            "model_is_transition_area": None,
            "model_blocker_type": None,
            "raw_response": {"error": str(error)},
        }

    @staticmethod
    def _should_retry_for_result(
        verify_result: dict[str, Any],
        config: TransitionRetryConfig,
    ) -> tuple[bool, str | None]:
        parse_status = str(verify_result.get("parse_status") or "").strip().lower()
        if config.retry_on_parse_error and parse_status == "fail_safe_parse_error":
            return True, "parse_error"
        if config.retry_on_valid_prediction and isinstance(
            verify_result.get("predicted_passable"),
            bool,
        ):
            return True, "valid_prediction"
        return False, None
