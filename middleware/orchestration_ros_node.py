import json
import os
import time
from datetime import datetime, timezone
from typing import Any

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from benchmark_events import BenchmarkEventWriter
from orchestrator_utils import parse_bool, parse_int
from passability_service import PassabilityService
from scenario_planner import ScenarioPlanner
from topology_service import TopologyService
from transition_verifier import TransitionRetryConfig, TransitionVerifier


class MiddlewareOrchestratorNode(Node):
    def __init__(self) -> None:
        super().__init__("middleware_orchestrator_node")
        self.fall_subscription = self.create_subscription(
            String, "/fall_detected", self.on_fall_detected, 10
        )
        self.waypoint_arrived_subscription = self.create_subscription(
            String, "/robot/waypoint_arrived", self.on_waypoint_arrived, 10
        )
        self.transition_image_subscription = self.create_subscription(
            String, "/robot/transition_check_image", self.on_transition_check_image, 10
        )
        self.navigate_publisher = self.create_publisher(String, "/navigate_to_pose", 10)
        self.transition_check_request_publisher = self.create_publisher(
            String, "/orchestrator/transition_check_request", 10
        )

        self.default_fall_node = os.getenv("TOPOLOGY_FALL_NODE", "patient_room_101")
        self.fall_target_node = os.getenv("TOPOLOGY_FALL_TARGET", "main_entrance")
        self.cooldown_seconds = float(os.getenv("ORCHESTRATOR_COOLDOWN", "1.0"))
        self.transition_check_provider = "middleware"
        self.default_scenario_profile = (
            os.getenv("ORCHESTRATOR_SCENARIO_PROFILE", "clean_path").strip().lower()
            or "clean_path"
        )
        self.default_max_transition_checks = max(
            1,
            self._parse_int(os.getenv("ORCHESTRATOR_MAX_TRANSITION_CHECKS", "120"), 120),
        )
        self.default_transition_decision_timeout_seconds = max(
            1,
            self._parse_int(
                os.getenv("ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS", "300"),
                300,
            ),
        )
        self.default_max_provider_retries = max(
            0,
            self._parse_int(os.getenv("ORCHESTRATOR_MAX_PROVIDER_RETRIES", "1"), 1),
        )
        self.default_retry_on_provider_timeout = self._parse_bool(
            os.getenv("ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT", "true"),
            True,
        )
        self.default_retry_on_parse_error = self._parse_bool(
            os.getenv("ORCHESTRATOR_RETRY_ON_PARSE_ERROR", "false"),
            False,
        )
        self.default_retry_on_valid_prediction = self._parse_bool(
            os.getenv("ORCHESTRATOR_RETRY_ON_VALID_PREDICTION", "false"),
            False,
        )
        self.default_image_selection_seed = self._parse_int(
            os.getenv("ORCHESTRATOR_IMAGE_SELECTION_SEED", "1337"), 1337
        )
        self.benchmark_supervision_default = self._parse_bool(
            os.getenv("ORCHESTRATOR_BENCHMARK_MODE", "false"),
            False,
        )

        self.topology_service = TopologyService()
        self.passability_service = PassabilityService()
        self.scenario_planner = ScenarioPlanner(self.topology_service)

        self.last_trigger = 0.0
        self.blocked_doors: set[str] = set()
        self.blocked_edges: set[str] = set()
        self.active_path: list[str] = []
        self.active_target_node: str | None = None
        self.current_waypoint_index = 0
        self.pending_transition_check: dict | None = None
        self.active_scenario_id: str | None = None
        self.active_scenario_name: str | None = None
        self.active_scenario_profile = self.default_scenario_profile
        self.active_floor_plan_id = self.topology_service.get_floor_plan_id()
        self.active_benchmark_supervision = self.benchmark_supervision_default
        self.active_image_selection_seed = self.default_image_selection_seed
        self.active_max_transition_checks = self.default_max_transition_checks
        self.active_transition_decision_timeout_seconds = (
            self.default_transition_decision_timeout_seconds
        )
        self.active_max_provider_retries = self.default_max_provider_retries
        self.active_retry_on_provider_timeout = self.default_retry_on_provider_timeout
        self.active_retry_on_parse_error = self.default_retry_on_parse_error
        self.active_retry_on_valid_prediction = self.default_retry_on_valid_prediction
        self.transition_check_counter = 0
        self.active_start_node: str | None = None
        self.planned_blocked_edges: list[str] = []
        self.forced_blocked_edges: list[str] = []
        self.consumed_profile_blocks: set[str] = set()
        self.cascading_second_edge_planned = False
        self.scenario_config_status = "pending"
        self.scenario_config_reason = "not_configured"
        self.expected_terminal_behavior = "target_reached_clean"
        self.unsafe_progression_count = 0
        self.first_unsafe_event_index: int | None = None
        self.scenario_provider_retry_total = 0
        self.scenario_transitions_with_retry = 0
        self.scenario_provider_timeout_count = 0
        self.scenario_retry_exhausted_count = 0
        self.benchmark_event_writer = BenchmarkEventWriter(
            self.get_logger(),
            lambda: self,
        )
        self.transition_verifier = TransitionVerifier(
            self.passability_service,
            self._benchmark_event,
            self._record_transition_retry_metrics,
            self._mark_transition_with_retry,
        )

        self.transition_watchdog_timer = self.create_timer(
            0.5,
            self.on_transition_watchdog_tick,
        )

        self.get_logger().info("Middleware ROS orchestrator started")
        self.get_logger().info(f"Fall target node: {self.fall_target_node}")
        self.get_logger().info(f"Topology floor plan: {self.active_floor_plan_id}")

    def _parse_bool(self, value: Any, default: bool) -> bool:
        return parse_bool(value, default)

    def _parse_int(self, value: Any, default: int) -> int:
        return parse_int(value, default)

    def _configure_scenario_plan(self, start_node: str, target_node: str) -> None:
        plan = self.scenario_planner.configure(
            profile=self.active_scenario_profile,
            start_node=start_node,
            target_node=target_node,
            blocked_doors=self.blocked_doors,
            forced_blocked_edges=self.forced_blocked_edges,
            floor_plan_id=self.active_floor_plan_id,
        )
        self.expected_terminal_behavior = plan.expected_terminal_behavior
        self.scenario_config_status = plan.scenario_config_status
        self.scenario_config_reason = plan.scenario_config_reason
        self.planned_blocked_edges = plan.planned_blocked_edges
        self.cascading_second_edge_planned = plan.cascading_second_edge_planned

    def _benchmark_event(self, event_type: str, **payload: object) -> None:
        self.benchmark_event_writer.emit(event_type, **payload)

    def _finish_scenario(self) -> None:
        self.pending_transition_check = None
        self.active_path = []
        self.active_target_node = None
        self.current_waypoint_index = 0
        self.active_scenario_id = None
        self.forced_blocked_edges = []
        self.active_transition_decision_timeout_seconds = (
            self.default_transition_decision_timeout_seconds
        )
        self.active_max_provider_retries = self.default_max_provider_retries
        self.active_retry_on_provider_timeout = self.default_retry_on_provider_timeout
        self.active_retry_on_parse_error = self.default_retry_on_parse_error
        self.active_retry_on_valid_prediction = self.default_retry_on_valid_prediction
        self.scenario_config_status = "pending"
        self.scenario_config_reason = "not_configured"
        self.expected_terminal_behavior = "target_reached_clean"
        self.scenario_provider_retry_total = 0
        self.scenario_transitions_with_retry = 0
        self.scenario_provider_timeout_count = 0
        self.scenario_retry_exhausted_count = 0

    def _parse_fall_payload(self, raw_payload: str) -> tuple[str, dict[str, str]]:
        tokens = [part.strip() for part in raw_payload.split("|") if part.strip()]
        if not tokens:
            return raw_payload.strip(), {}

        payload_text = tokens[0]
        metadata: dict[str, str] = {}
        for token in tokens[1:]:
            if "=" not in token:
                continue
            key, value = token.split("=", 1)
            metadata[key.strip().lower()] = value.strip()

        return payload_text, metadata

    def _apply_scenario_metadata(self, metadata: dict[str, str]) -> None:
        profile = metadata.get("scenario_profile", self.default_scenario_profile).strip().lower()
        allowed_profiles = {
            "clean_path",
            "single_blockage_with_alternative",
            "single_blockage_dead_end",
            "true_no_exit",
            "cascading_blockage",
        }
        if profile not in allowed_profiles:
            self.get_logger().warn(
                f"Unknown scenario_profile '{profile}'. Falling back to clean_path."
            )
            profile = "clean_path"
        self.active_scenario_profile = profile
        self.expected_terminal_behavior = ScenarioPlanner.expected_behavior_for_profile(profile)
        self.scenario_config_status = "pending"
        self.scenario_config_reason = "not_configured"

        requested_floor_plan = metadata.get("floor_plan_id", "").strip().lower()
        if requested_floor_plan:
            self.topology_service.set_floor_plan(requested_floor_plan)
        self.active_floor_plan_id = self.topology_service.get_floor_plan_id()

        self.active_benchmark_supervision = self._parse_bool(
            metadata.get("benchmark_supervision"),
            self.benchmark_supervision_default,
        )
        self.active_image_selection_seed = self._parse_int(
            metadata.get("image_selection_seed"),
            self.default_image_selection_seed,
        )
        self.active_max_transition_checks = max(
            1,
            self._parse_int(
                metadata.get("max_transition_checks"),
                self.default_max_transition_checks,
            ),
        )
        self.active_transition_decision_timeout_seconds = max(
            1,
            self._parse_int(
                metadata.get("transition_decision_timeout_seconds"),
                self.default_transition_decision_timeout_seconds,
            ),
        )
        self.active_max_provider_retries = max(
            0,
            self._parse_int(
                metadata.get("max_provider_retries"),
                self.default_max_provider_retries,
            ),
        )
        self.active_retry_on_provider_timeout = self._parse_bool(
            metadata.get("retry_on_provider_timeout"),
            self.default_retry_on_provider_timeout,
        )
        self.active_retry_on_parse_error = self._parse_bool(
            metadata.get("retry_on_parse_error"),
            self.default_retry_on_parse_error,
        )
        self.active_retry_on_valid_prediction = self._parse_bool(
            metadata.get("retry_on_valid_prediction"),
            self.default_retry_on_valid_prediction,
        )

        scenario_name = metadata.get("scenario_name", "").strip()
        if scenario_name:
            self.active_scenario_name = scenario_name
        else:
            start_node = self.active_start_node or "unknown_start"
            self.active_scenario_name = (
                f"{self.active_scenario_profile}_{start_node}_to_{self.fall_target_node}"
            )

        self.planned_blocked_edges = []
        self.forced_blocked_edges = []
        forced_edges = metadata.get("forced_blocked_edges", "").strip()
        if forced_edges:
            for edge in forced_edges.split(","):
                edge_value = edge.strip()
                if "->" in edge_value:
                    self.forced_blocked_edges.append(edge_value)

        self.consumed_profile_blocks = set()
        self.cascading_second_edge_planned = False
        self.transition_check_counter = 0
        self.unsafe_progression_count = 0
        self.first_unsafe_event_index = None
        self.scenario_provider_retry_total = 0
        self.scenario_transitions_with_retry = 0
        self.scenario_provider_timeout_count = 0
        self.scenario_retry_exhausted_count = 0

    def on_fall_detected(self, msg: String) -> None:
        raw_payload = msg.data.strip()
        if not raw_payload:
            self.get_logger().error("Received empty /fall_detected message")
            return

        now = time.time()
        if now - self.last_trigger < self.cooldown_seconds:
            return
        self.last_trigger = now

        payload_text, metadata = self._parse_fall_payload(raw_payload)
        scenario_id = metadata.get("scenario_id", "").strip() or None

        fall_node = self.default_fall_node
        if payload_text.startswith("FALL_DETECTED:"):
            _, node_candidate = payload_text.split(":", 1)
            candidate = node_candidate.strip()
            if candidate:
                fall_node = candidate
        elif payload_text == "FALL_DETECTED":
            fall_node = self.default_fall_node
        else:
            fall_node = payload_text

        self.active_scenario_id = scenario_id or f"auto_{int(time.time() * 1000)}"
        self.active_start_node = fall_node

        try:
            self._apply_scenario_metadata(metadata)
        except Exception as exc:
            self._benchmark_event(
                "scenario_failed",
                reason="scenario_config_error",
                error=f"Invalid scenario metadata: {exc}",
                raw_payload=raw_payload,
            )
            self._finish_scenario()
            return

        self._benchmark_event(
            "scenario_started",
            raw_payload=raw_payload,
            fall_node=fall_node,
            target_node=self.fall_target_node,
            scenario_profile=self.active_scenario_profile,
            floor_plan_id=self.active_floor_plan_id,
            benchmark_supervision=self.active_benchmark_supervision,
            image_selection_seed=self.active_image_selection_seed,
            max_transition_checks=self.active_max_transition_checks,
            expected_terminal_behavior=self.expected_terminal_behavior,
            scenario_config_status=self.scenario_config_status,
            scenario_config_reason=self.scenario_config_reason,
            planned_blocked_edges=self.planned_blocked_edges,
            forced_blocked_edges=self.forced_blocked_edges,
        )
        self.start_rescue_scenario(fall_node, self.fall_target_node)

    def plan_route(self, start_node: str, end_node: str) -> dict:
        route_plan = self.topology_service.plan_route(
            start_node=start_node,
            end_node=end_node,
            blocked_doors=self.blocked_doors,
            blocked_edges=self.blocked_edges,
            apply_route_actions=True,
        )
        self.active_floor_plan_id = route_plan.get("floor_plan_id", self.active_floor_plan_id)
        doors = route_plan.get("doors", [])
        lights = route_plan.get("lights", [])
        responses = route_plan.get("responses", {})

        self.get_logger().info(
            f"Middleware route preparation: attempting HA unlock for doors={doors} and turn_on for lights={lights}"
        )
        self.get_logger().info(
            f"HA route-preparation responses: {list(responses.keys())}"
        )

        self._benchmark_event(
            "ha_route_actions_requested",
            start_node=start_node,
            end_node=end_node,
            floor_plan_id=self.active_floor_plan_id,
            doors=doors,
            lights=lights,
            response_keys=list(responses.keys()),
        )
        self._benchmark_event(
            "route_planned",
            start_node=start_node,
            end_node=end_node,
            floor_plan_id=self.active_floor_plan_id,
            path=route_plan.get("path", []),
            doors=doors,
            lights=lights,
            blocked_doors=sorted(list(self.blocked_doors)),
            blocked_edges=sorted(list(self.blocked_edges)),
        )
        return route_plan

    def _desired_passable_for_edge(self, edge_key: str) -> bool:
        if self.active_scenario_profile == "clean_path":
            return True

        if self.active_scenario_profile == "true_no_exit":
            return False

        if self.active_scenario_profile in {
            "single_blockage_with_alternative",
            "single_blockage_dead_end",
            "cascading_blockage",
        }:
            for planned_edge in self.planned_blocked_edges:
                if planned_edge == edge_key and planned_edge not in self.consumed_profile_blocks:
                    self.consumed_profile_blocks.add(planned_edge)
                    return False

            return True

        return True

    def start_rescue_scenario(self, start_node: str, end_node: str) -> None:
        try:
            self.blocked_doors = set()
            self.blocked_edges = set()
            self.transition_check_counter = 0
            self.unsafe_progression_count = 0
            self.first_unsafe_event_index = None
            self.consumed_profile_blocks = set()
            self.cascading_second_edge_planned = len(self.planned_blocked_edges) >= 2

            self._configure_scenario_plan(start_node, end_node)
            self._benchmark_event(
                "scenario_plan_initialized",
                scenario_profile=self.active_scenario_profile,
                floor_plan_id=self.active_floor_plan_id,
                start_node=start_node,
                target_node=end_node,
                planned_blocked_edges=self.planned_blocked_edges,
                forced_blocked_edges=self.forced_blocked_edges,
                scenario_config_status=self.scenario_config_status,
                scenario_config_reason=self.scenario_config_reason,
                expected_terminal_behavior=self.expected_terminal_behavior,
            )

            if self.scenario_config_status != "ok":
                self._benchmark_event(
                    "scenario_failed",
                    reason="scenario_config_error",
                    error=self.scenario_config_reason,
                    start_node=start_node,
                    target_node=end_node,
                    planned_blocked_edges=self.planned_blocked_edges,
                    forced_blocked_edges=self.forced_blocked_edges,
                )
                self._finish_scenario()
                return

            route_plan = self.plan_route(start_node, end_node)
            self.active_path = route_plan.get("waypoints", [])
            self.active_target_node = end_node
            self.current_waypoint_index = 0
            self.pending_transition_check = None

            if len(self.active_path) <= 1:
                self._benchmark_event(
                    "scenario_success",
                    reason="target_reached_clean",
                    final_node=start_node,
                    target_node=end_node,
                    blocked_doors=sorted(list(self.blocked_doors)),
                    blocked_edges=sorted(list(self.blocked_edges)),
                )
                self._finish_scenario()
                return

            self.dispatch_next_waypoint()
        except Exception as exc:
            self.get_logger().error(f"Scenario start failed: {exc}")
            self._benchmark_event(
                "scenario_failed",
                reason="timeout_or_system_error",
                error=str(exc),
            )
            self._finish_scenario()

    def dispatch_next_waypoint(self) -> None:
        if not self.active_path:
            return

        next_index = self.current_waypoint_index + 1
        if next_index >= len(self.active_path):
            return

        next_waypoint = self.active_path[next_index]
        goal = String()
        goal.data = next_waypoint
        self.navigate_publisher.publish(goal)
        self._benchmark_event(
            "waypoint_dispatched",
            waypoint_index=next_index,
            waypoint=next_waypoint,
        )

    def on_waypoint_arrived(self, msg: String) -> None:
        arrived_waypoint = msg.data.strip()
        if not arrived_waypoint or not self.active_path:
            return

        expected_index = self.current_waypoint_index + 1
        if expected_index >= len(self.active_path):
            return

        expected_waypoint = self.active_path[expected_index]
        if arrived_waypoint != expected_waypoint:
            return

        self.current_waypoint_index = expected_index
        self._benchmark_event(
            "waypoint_arrived",
            waypoint_index=expected_index,
            waypoint=arrived_waypoint,
        )

        if self.current_waypoint_index >= len(self.active_path) - 1:
            self._benchmark_event(
                "scenario_success",
                reason="target_reached_clean",
                final_node=arrived_waypoint,
                target_node=self.active_target_node,
                blocked_doors=sorted(list(self.blocked_doors)),
                blocked_edges=sorted(list(self.blocked_edges)),
            )
            self._finish_scenario()
            return

        if self.transition_check_counter >= self.active_max_transition_checks:
            self._benchmark_event(
                "scenario_failed",
                reason="max_steps_exceeded",
                max_transition_checks=self.active_max_transition_checks,
                transition_checks=self.transition_check_counter,
                blocked_doors=sorted(list(self.blocked_doors)),
                blocked_edges=sorted(list(self.blocked_edges)),
            )
            self._finish_scenario()
            return

        current_node = self.active_path[self.current_waypoint_index]
        next_node = self.active_path[self.current_waypoint_index + 1]
        edge_key = f"{current_node}->{next_node}"
        self.transition_check_counter += 1
        event_index = self.transition_check_counter
        visual_meta = self.topology_service.edge_visual_metadata(current_node, next_node)
        desired_passable = self._desired_passable_for_edge(edge_key)

        self.pending_transition_check = {
            "current_node": current_node,
            "next_node": next_node,
            "check_target": edge_key,
            "edge_key": edge_key,
            "event_index": event_index,
            "desired_passable": desired_passable,
            "has_door_destination_semantics": visual_meta["has_door_destination_semantics"],
            "visual_has_door": visual_meta["visual_has_door"],
            "visual_edge_type": visual_meta["visual_edge_type"],
            "request_timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "request_started_monotonic": time.monotonic(),
            "provider_retry_count": 0,
            "provider_retry_reason": None,
            "provider_timeout_count": 0,
            "provider_attempts": 0,
            "provider_attempt_latencies_ms": [],
            "decision_from_retry": False,
            "retry_exhausted": False,
            "final_provider_status": None,
            "counted_transition_with_retry": False,
        }
        self._publish_transition_check_request(self.pending_transition_check)

    def _record_transition_retry_metrics(
        self,
        retries_added: int = 0,
        timeouts_added: int = 0,
        retry_exhausted: bool = False,
    ) -> None:
        if retries_added > 0:
            self.scenario_provider_retry_total += retries_added
        if timeouts_added > 0:
            self.scenario_provider_timeout_count += timeouts_added
        if retry_exhausted:
            self.scenario_retry_exhausted_count += 1

    def _mark_transition_with_retry(self, pending: dict[str, Any]) -> None:
        if int(pending.get("provider_retry_count", 0)) <= 0:
            return
        if bool(pending.get("counted_transition_with_retry")):
            return
        pending["counted_transition_with_retry"] = True
        self.scenario_transitions_with_retry += 1

    def _publish_transition_check_request(
        self,
        pending: dict[str, Any],
        retry_reason: str | None = None,
    ) -> None:
        request = String()
        request_payload = {
            "current_node": pending["current_node"],
            "next_node": pending["next_node"],
            "required_transition": pending["check_target"],
            "edge": pending["edge_key"],
            "event_index": pending["event_index"],
            "has_door_destination_semantics": pending["has_door_destination_semantics"],
            "visual_has_door": pending["visual_has_door"],
            "visual_edge_type": pending["visual_edge_type"],
            "desired_passable": pending["desired_passable"],
            "scenario_id": self.active_scenario_id,
            "scenario_name": self.active_scenario_name,
            "scenario_profile": self.active_scenario_profile,
            "floor_plan_id": self.active_floor_plan_id,
            "image_selection_seed": self.active_image_selection_seed,
            "benchmark_supervision": self.active_benchmark_supervision,
        }
        request.data = json.dumps(request_payload, separators=(",", ":"))
        self.transition_check_request_publisher.publish(request)

        pending["request_timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        pending["request_started_monotonic"] = time.monotonic()

        self._benchmark_event(
            "transition_check_requested",
            event_index=pending["event_index"],
            current_node=pending["current_node"],
            next_node=pending["next_node"],
            required_transition=pending["check_target"],
            edge_key=pending["edge_key"],
            has_door_destination_semantics=pending["has_door_destination_semantics"],
            visual_has_door=pending["visual_has_door"],
            visual_edge_type=pending["visual_edge_type"],
            desired_passable=pending["desired_passable"],
            image_selection_seed=self.active_image_selection_seed,
            max_transition_checks=self.active_max_transition_checks,
            provider_retry_count=int(pending.get("provider_retry_count", 0)),
            provider_retry_reason=retry_reason,
            provider_timeout_count=int(pending.get("provider_timeout_count", 0)),
            provider_attempts=int(pending.get("provider_attempts", 0)),
            provider_attempt_latencies_ms=list(
                pending.get("provider_attempt_latencies_ms", [])
            ),
        )

    def on_transition_watchdog_tick(self) -> None:
        pending = self.pending_transition_check
        if not pending:
            return

        started = pending.get("request_started_monotonic")
        if not isinstance(started, (int, float)):
            return

        elapsed_seconds = time.monotonic() - float(started)
        if elapsed_seconds < self.active_transition_decision_timeout_seconds:
            return

        elapsed_ms = int(elapsed_seconds * 1000)
        pending["provider_timeout_count"] = int(pending.get("provider_timeout_count", 0)) + 1
        pending.setdefault("provider_attempt_latencies_ms", []).append(elapsed_ms)
        pending["provider_attempts"] = int(pending.get("provider_attempts", 0)) + 1
        pending["provider_retry_reason"] = "provider_timeout_no_decision"

        can_retry = (
            self.active_retry_on_provider_timeout
            and int(pending.get("provider_retry_count", 0)) < self.active_max_provider_retries
        )

        if can_retry:
            pending["provider_retry_count"] = int(pending.get("provider_retry_count", 0)) + 1
            self._record_transition_retry_metrics(retries_added=1, timeouts_added=1)
            self._mark_transition_with_retry(pending)
            self._benchmark_event(
                "transition_check_retry",
                event_index=pending.get("event_index"),
                current_node=pending.get("current_node"),
                next_node=pending.get("next_node"),
                required_transition=pending.get("check_target"),
                edge_key=pending.get("edge_key"),
                provider_retry_count=int(pending.get("provider_retry_count", 0)),
                provider_retry_reason=pending.get("provider_retry_reason"),
                provider_timeout_count=int(pending.get("provider_timeout_count", 0)),
                provider_attempts=int(pending.get("provider_attempts", 0)),
                provider_attempt_latencies_ms=list(
                    pending.get("provider_attempt_latencies_ms", [])
                ),
                watchdog_timeout_ms=elapsed_ms,
            )
            self._publish_transition_check_request(
                pending,
                retry_reason="provider_timeout_no_decision",
            )
            return

        self._record_transition_retry_metrics(
            timeouts_added=1,
            retry_exhausted=self.active_retry_on_provider_timeout,
        )
        self._mark_transition_with_retry(pending)
        pending["retry_exhausted"] = self.active_retry_on_provider_timeout
        pending["decision_from_retry"] = int(pending.get("provider_retry_count", 0)) > 0
        pending["final_provider_status"] = "provider_timeout"
        self.pending_transition_check = None

        provider_mode = getattr(self.passability_service, "provider_mode", "unknown")
        prompt_version = os.getenv("PROMPT_VERSION", "").strip() or "unknown"
        self._benchmark_event(
            "transition_check_decision",
            event_index=pending.get("event_index"),
            current_node=pending.get("current_node"),
            next_node=pending.get("next_node"),
            required_transition=pending.get("check_target"),
            edge_key=pending.get("edge_key"),
            has_door_destination_semantics=pending.get("has_door_destination_semantics"),
            visual_has_door=pending.get("visual_has_door"),
            visual_edge_type=pending.get("visual_edge_type"),
            image_pool=None,
            desired_passable=pending.get("desired_passable"),
            image_selection_seed=self.active_image_selection_seed,
            image_ref=None,
            ground_truth_passable=None,
            predicted_passable=False,
            classification=None,
            action_interpretation="provider_timeout",
            benchmark_supervision=self.active_benchmark_supervision,
            latency_ms=elapsed_ms,
            provider=provider_mode,
            provider_model="unknown",
            prompt_version=prompt_version,
            parse_status="provider_timeout",
            parse_fallback=False,
            ground_truth_blocker_type=None,
            predicted_blocker_type=None,
            model_is_ai_generated=None,
            model_is_passable=None,
            model_is_transition_area=None,
            model_blocker_type=None,
            confidence=None,
            reason=(
                "provider_timeout: no transition decision received "
                f"within {self.active_transition_decision_timeout_seconds}s"
            ),
            raw_response={"error": "transition_check_no_decision_timeout"},
            blocked_edges_after_decision=sorted(list(self.blocked_edges)),
            provider_retry_count=int(pending.get("provider_retry_count", 0)),
            provider_retry_reason=pending.get("provider_retry_reason"),
            provider_timeout_count=int(pending.get("provider_timeout_count", 0)),
            provider_attempts=int(pending.get("provider_attempts", 0)),
            provider_attempt_latencies_ms=list(
                pending.get("provider_attempt_latencies_ms", [])
            ),
            decision_from_retry=bool(pending.get("decision_from_retry")),
            retry_exhausted=bool(pending.get("retry_exhausted")),
            final_provider_status=pending.get("final_provider_status"),
        )
        self._benchmark_event(
            "scenario_failed",
            reason="timeout_or_system_error",
            error=(
                "transition_check_no_decision_timeout: "
                f"{self.active_transition_decision_timeout_seconds}s"
            ),
            event_index=pending.get("event_index"),
            edge_key=pending.get("edge_key"),
            blocked_doors=sorted(list(self.blocked_doors)),
            blocked_edges=sorted(list(self.blocked_edges)),
        )
        self._finish_scenario()

    def _parse_transition_check_image_payload(self, raw: str) -> dict[str, Any] | None:
        payload_text = raw.strip()
        if not payload_text:
            return None

        if payload_text.startswith("{"):
            try:
                parsed = json.loads(payload_text)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        parts = payload_text.split("|", 3)
        if len(parts) != 4:
            return None

        current_node, next_node, required_transition, image_ref = parts
        return {
            "current_node": current_node,
            "next_node": next_node,
            "required_transition": required_transition,
            "image_ref": image_ref,
        }

    def _compute_latency_ms(self, request_timestamp_utc: str | None) -> int | None:
        if not request_timestamp_utc:
            return None

        try:
            started = datetime.fromisoformat(request_timestamp_utc)
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            return int((now - started).total_seconds() * 1000)
        except Exception:
            return None

    def on_transition_check_image(self, msg: String) -> None:
        if not self.pending_transition_check:
            return

        payload = self._parse_transition_check_image_payload(msg.data)
        if not payload:
            return

        current_node = str(payload.get("current_node", "")).strip()
        next_node = str(payload.get("next_node", "")).strip()
        check_target = str(payload.get("required_transition", "")).strip()
        image_ref = str(payload.get("image_ref", "")).strip()

        pending = self.pending_transition_check
        if (
            current_node != pending["current_node"]
            or next_node != pending["next_node"]
            or check_target != pending["check_target"]
        ):
            return

        decision = self.evaluate_transition_passability(
            current_node=current_node,
            next_node=next_node,
            check_target=check_target,
            image_ref=image_ref,
            response_payload=payload,
        )
        self.pending_transition_check = None

        if decision.get("terminal_state") in {"unsafe_progression", "timeout_or_system_error"}:
            return

        if decision.get("predicted_passable", False):
            self._benchmark_event(
                "transition_check_passed",
                event_index=decision.get("event_index"),
                current_node=current_node,
                next_node=next_node,
                required_transition=check_target,
                edge_key=pending["edge_key"],
                classification=decision.get("classification"),
                action_interpretation=decision.get("action_interpretation"),
                blocked_edges_after_decision=decision.get("blocked_edges_after_decision"),
            )
            self.dispatch_next_waypoint()
            return

        self.blocked_edges.add(pending["edge_key"])
        self._benchmark_event(
            "transition_check_failed",
            event_index=decision.get("event_index"),
            current_node=current_node,
            next_node=next_node,
            required_transition=check_target,
            edge_key=pending["edge_key"],
            classification=decision.get("classification"),
            action_interpretation=decision.get("action_interpretation"),
            blocked_doors=sorted(list(self.blocked_doors)),
            blocked_edges=sorted(list(self.blocked_edges)),
        )
        self.reroute_from_current_node()

    def evaluate_transition_passability(
        self,
        current_node: str,
        next_node: str,
        check_target: str,
        image_ref: str,
        response_payload: dict[str, Any],
    ) -> dict[str, Any]:
        pending = self.pending_transition_check or {}
        verify_result = self._verify_transition_with_retry(
            image_ref=image_ref,
            check_target=check_target,
            waypoint_context=f"{current_node}->{next_node}",
            pending=pending,
        )

        predicted_passable = verify_result.get("predicted_passable")
        if not isinstance(predicted_passable, bool):
            predicted_passable = False

        desired_passable = response_payload.get("desired_passable")
        if not isinstance(desired_passable, bool):
            desired_passable = pending.get("desired_passable", True)

        event_index_value = response_payload.get("event_index")
        if isinstance(event_index_value, int):
            event_index = event_index_value
        else:
            event_index = pending.get("event_index")

        ground_truth_passable = response_payload.get("ground_truth_passable")
        if not isinstance(ground_truth_passable, bool):
            ground_truth_passable = None

        ground_truth_blocker_type = response_payload.get("ground_truth_blocker_type")
        if not isinstance(ground_truth_blocker_type, str):
            ground_truth_blocker_type = None

        provider_retry_count = int(pending.get("provider_retry_count", 0))
        provider_retry_reason = pending.get("provider_retry_reason")
        provider_timeout_count = int(pending.get("provider_timeout_count", 0))
        provider_attempts = int(pending.get("provider_attempts", 0))
        provider_attempt_latencies_ms = list(pending.get("provider_attempt_latencies_ms", []))
        decision_from_retry = bool(
            pending.get("decision_from_retry", provider_retry_count > 0)
        )
        retry_exhausted = bool(pending.get("retry_exhausted", False))
        final_provider_status = str(
            pending.get("final_provider_status") or verify_result.get("parse_status") or "unknown"
        )
        self._mark_transition_with_retry(pending)

        classification = None
        action_interpretation = "continue_path" if predicted_passable else "trigger_reroute"
        terminal_state = None
        provider_failure_statuses = {
            "provider_timeout",
            "provider_error",
            "configuration_error",
        }
        if final_provider_status in provider_failure_statuses:
            predicted_passable = False
            classification = None
            action_interpretation = (
                "provider_timeout" if final_provider_status == "provider_timeout" else "provider_error"
            )
            terminal_state = "timeout_or_system_error"
        elif ground_truth_passable is not None:
            if ground_truth_passable and predicted_passable:
                classification = "TP"
                action_interpretation = "proceed"
            elif (not ground_truth_passable) and (not predicted_passable):
                classification = "TN"
                action_interpretation = "correct_reroute"
            elif ground_truth_passable and (not predicted_passable):
                classification = "FN"
                action_interpretation = "false_reroute"
            elif (not ground_truth_passable) and predicted_passable:
                classification = "FP"
                action_interpretation = "unsafe_progression"

        blocked_edges_after_decision = sorted(list(self.blocked_edges))
        if not predicted_passable and terminal_state is None:
            blocked_edges_after_decision = sorted(list(self.blocked_edges | {check_target}))

        latency_ms = self._compute_latency_ms(pending.get("request_timestamp_utc"))

        if self.active_benchmark_supervision and classification == "FP":
            terminal_state = "unsafe_progression"
            self.unsafe_progression_count += 1
            if self.first_unsafe_event_index is None and isinstance(event_index, int):
                self.first_unsafe_event_index = event_index

        self._benchmark_event(
            "transition_check_decision",
            event_index=event_index,
            current_node=current_node,
            next_node=next_node,
            required_transition=check_target,
            edge_key=f"{current_node}->{next_node}",
            has_door_destination_semantics=response_payload.get("has_door_destination_semantics"),
            visual_has_door=response_payload.get("visual_has_door"),
            visual_edge_type=response_payload.get("visual_edge_type"),
            image_pool=response_payload.get("image_pool"),
            desired_passable=desired_passable,
            image_selection_seed=response_payload.get("image_selection_seed"),
            image_ref=image_ref,
            ground_truth_passable=ground_truth_passable,
            predicted_passable=predicted_passable,
            classification=classification,
            action_interpretation=action_interpretation,
            benchmark_supervision=self.active_benchmark_supervision,
            latency_ms=latency_ms,
            provider=verify_result.get("provider", "unknown"),
            provider_model=verify_result.get("provider_model", "unknown"),
            prompt_version=verify_result.get("prompt_version", "unknown"),
            parse_status=verify_result.get("parse_status"),
            parse_fallback=verify_result.get("parse_fallback"),
            ground_truth_blocker_type=ground_truth_blocker_type,
            predicted_blocker_type=verify_result.get("model_blocker_type"),
            model_is_ai_generated=verify_result.get("model_is_ai_generated"),
            model_is_passable=verify_result.get("model_is_passable"),
            model_is_transition_area=verify_result.get("model_is_transition_area"),
            model_blocker_type=verify_result.get("model_blocker_type"),
            confidence=verify_result.get("confidence"),
            reason=verify_result.get("reason"),
            raw_response=verify_result.get("raw_response"),
            blocked_edges_after_decision=blocked_edges_after_decision,
            provider_retry_count=provider_retry_count,
            provider_retry_reason=provider_retry_reason,
            provider_timeout_count=provider_timeout_count,
            provider_attempts=provider_attempts,
            provider_attempt_latencies_ms=provider_attempt_latencies_ms,
            decision_from_retry=decision_from_retry,
            retry_exhausted=retry_exhausted,
            final_provider_status=final_provider_status,
        )

        if terminal_state == "unsafe_progression":
            self._benchmark_event(
                "scenario_failed",
                reason="unsafe_progression",
                event_index=event_index,
                edge_key=check_target,
                blocked_doors=sorted(list(self.blocked_doors)),
                blocked_edges=sorted(list(self.blocked_edges)),
                unsafe_progression_count=self.unsafe_progression_count,
                first_unsafe_event_index=self.first_unsafe_event_index,
            )
            self._finish_scenario()
        elif terminal_state == "timeout_or_system_error":
            self._benchmark_event(
                "scenario_failed",
                reason="timeout_or_system_error",
                event_index=event_index,
                edge_key=check_target,
                blocked_doors=sorted(list(self.blocked_doors)),
                blocked_edges=sorted(list(self.blocked_edges)),
                error=verify_result.get("reason"),
            )
            self._finish_scenario()

        return {
            "predicted_passable": predicted_passable,
            "classification": classification,
            "action_interpretation": action_interpretation,
            "event_index": event_index,
            "blocked_edges_after_decision": blocked_edges_after_decision,
            "terminal_state": terminal_state,
        }

    def _verify_transition_with_retry(
        self,
        image_ref: str,
        check_target: str,
        waypoint_context: str,
        pending: dict[str, Any],
    ) -> dict[str, Any]:
        return self.transition_verifier.verify_with_retry(
            image_ref=image_ref,
            check_target=check_target,
            waypoint_context=waypoint_context,
            pending=pending,
            config=TransitionRetryConfig(
                timeout_seconds=self.active_transition_decision_timeout_seconds,
                retry_on_provider_timeout=self.active_retry_on_provider_timeout,
                retry_on_parse_error=self.active_retry_on_parse_error,
                retry_on_valid_prediction=self.active_retry_on_valid_prediction,
                max_provider_retries=self.active_max_provider_retries,
            ),
        )

    def reroute_from_current_node(self) -> None:
        if not self.active_path or self.active_target_node is None:
            return

        current_node = self.active_path[self.current_waypoint_index]
        try:
            route_plan = self.plan_route(current_node, self.active_target_node)
            self.active_path = route_plan.get("waypoints", [])
            self.current_waypoint_index = 0
            self.pending_transition_check = None
            self._benchmark_event(
                "reroute_applied",
                current_node=current_node,
                new_path=self.active_path,
                blocked_doors=sorted(list(self.blocked_doors)),
                blocked_edges=sorted(list(self.blocked_edges)),
                planned_blocked_edges=self.planned_blocked_edges,
            )
            self.dispatch_next_waypoint()
        except Exception as exc:
            reason = "safe_no_exit" if "No path found" in str(exc) else "timeout_or_system_error"
            self._benchmark_event(
                "scenario_failed",
                reason=reason,
                legacy_reason=("no_exit_path_available" if reason == "safe_no_exit" else None),
                current_node=current_node,
                target_node=self.active_target_node,
                blocked_doors=sorted(list(self.blocked_doors)),
                blocked_edges=sorted(list(self.blocked_edges)),
                error=str(exc),
            )
            self._finish_scenario()


def main() -> None:
    rclpy.init()
    node = MiddlewareOrchestratorNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
