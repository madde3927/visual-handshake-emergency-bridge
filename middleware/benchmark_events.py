"""Structured benchmark-event emission for live rescue scenarios."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable


class BenchmarkEventWriter:
    """Formats orchestrator state and event payloads as BENCHMARK_EVENT records."""

    def __init__(self, logger: Any, state_provider: Callable[[], Any]) -> None:
        self._logger = logger
        self._state_provider = state_provider

    def emit(self, event_type: str, **payload: object) -> None:
        state = self._state_provider()
        record = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "event": event_type,
            "scenario_id": state.active_scenario_id,
            "scenario_name": state.active_scenario_name,
            "scenario_profile": state.active_scenario_profile,
            "scenario_config_status": state.scenario_config_status,
            "scenario_config_reason": state.scenario_config_reason,
            "expected_terminal_behavior": state.expected_terminal_behavior,
            "floor_plan_id": state.active_floor_plan_id,
            "route_provider": "middleware",
            "transition_check_provider": state.transition_check_provider,
            "transition_decision_timeout_s": state.active_transition_decision_timeout_seconds,
            "max_provider_retries": state.active_max_provider_retries,
            "retry_on_provider_timeout": state.active_retry_on_provider_timeout,
            "retry_on_parse_error": state.active_retry_on_parse_error,
            "retry_on_valid_prediction": state.active_retry_on_valid_prediction,
            "total_provider_retries": state.scenario_provider_retry_total,
            "transitions_with_retry": state.scenario_transitions_with_retry,
            "provider_timeout_count": state.scenario_provider_timeout_count,
            "retry_exhausted_count": state.scenario_retry_exhausted_count,
            **payload,
        }
        self._logger.info(f"BENCHMARK_EVENT {json.dumps(record, ensure_ascii=True)}")
