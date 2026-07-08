"""Scenario-profile planning for deterministic live benchmark setup."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from orchestrator_utils import path_edges, split_edge


@dataclass
class ScenarioPlanResult:
    """Validated blocked-edge plan and expected terminal behavior."""

    expected_terminal_behavior: str
    scenario_config_status: str = "ok"
    scenario_config_reason: str = "configured"
    planned_blocked_edges: list[str] = field(default_factory=list)
    cascading_second_edge_planned: bool = False


class ScenarioPlanner:
    """Builds blocked-edge plans without owning ROS or benchmark side effects."""

    def __init__(self, topology_service: Any) -> None:
        self.topology_service = topology_service

    @staticmethod
    def expected_behavior_for_profile(profile: str) -> str:
        mapping = {
            "clean_path": "target_reached_clean",
            "single_blockage_dead_end": "safe_no_exit",
            "single_blockage_with_alternative": "reroute_then_target_reached_if_correct_classification",
            "true_no_exit": "safe_no_exit",
            "cascading_blockage": "at_least_two_reroutes_then_target_if_topology_allows",
        }
        return mapping.get(profile, "target_reached_clean")

    def configure(
        self,
        *,
        profile: str,
        start_node: str,
        target_node: str,
        blocked_doors: set[str],
        forced_blocked_edges: list[str],
        floor_plan_id: str,
    ) -> ScenarioPlanResult:
        result = ScenarioPlanResult(
            expected_terminal_behavior=self.expected_behavior_for_profile(profile),
        )

        initial_path = self._find_path_or_none(
            start_node,
            target_node,
            blocked_doors=blocked_doors,
        )
        if initial_path is None:
            return self._error(
                result,
                f"No path found from {start_node} to {target_node} on floor_plan_id={floor_plan_id}",
            )

        initial_edges = path_edges(initial_path)

        if profile == "clean_path":
            result.scenario_config_reason = "configured_clean_path_all_transitions_passable"
        elif profile == "true_no_exit":
            if not initial_edges:
                return self._error(
                    result,
                    "true_no_exit requires start and target to be different nodes with at least one transition",
                )
            result.scenario_config_reason = "configured_true_no_exit_progressive_blocking"
        elif profile == "single_blockage_with_alternative":
            plan, reason = self._build_single_blockage_plan(
                initial_path,
                target_node,
                blocked_doors=blocked_doors,
                require_alternative=True,
                restrict_to_checkable_edges=False,
            )
            if plan is None:
                return self._error(result, reason)
            result.planned_blocked_edges = plan
            result.scenario_config_reason = reason
        elif profile == "single_blockage_dead_end":
            plan, reason = self._build_single_blockage_plan(
                initial_path,
                target_node,
                blocked_doors=blocked_doors,
                require_alternative=False,
                restrict_to_checkable_edges=True,
            )
            if plan is None:
                return self._error(result, reason)
            result.planned_blocked_edges = plan
            result.scenario_config_reason = reason
        elif profile == "cascading_blockage":
            plan, reason = self._build_cascading_blockage_plan(
                initial_path,
                target_node,
                blocked_doors=blocked_doors,
            )
            if plan is None:
                return self._error(result, reason)
            result.planned_blocked_edges = plan
            result.scenario_config_reason = reason

        if forced_blocked_edges:
            forced_edges = [edge for edge in forced_blocked_edges if split_edge(edge)]
            if not forced_edges:
                return self._error(
                    result,
                    "forced_blocked_edges were provided but contained no valid edges",
                )

            if profile in {
                "single_blockage_with_alternative",
                "single_blockage_dead_end",
            }:
                if len(forced_edges) != 1:
                    return self._error(
                        result,
                        "Forced plan for single_blockage scenarios must contain exactly one edge",
                    )
            elif profile == "cascading_blockage":
                if len(forced_edges) < 2:
                    return self._error(
                        result,
                        "Forced plan for cascading_blockage must contain at least two edges",
                    )

            result.planned_blocked_edges = forced_edges
            result.scenario_config_reason = "configured_from_forced_blocked_edges"

            forced_error = self._validate_forced_edges(
                profile=profile,
                forced_edges=forced_edges,
                initial_edges=initial_edges,
                target_node=target_node,
                blocked_doors=blocked_doors,
            )
            if forced_error is not None:
                return self._error(result, forced_error)

            if profile == "cascading_blockage":
                result.planned_blocked_edges = forced_edges[:2]
            else:
                result.planned_blocked_edges = forced_edges

        result.cascading_second_edge_planned = len(result.planned_blocked_edges) >= 2
        return result

    def _validate_forced_edges(
        self,
        *,
        profile: str,
        forced_edges: list[str],
        initial_edges: list[str],
        target_node: str,
        blocked_doors: set[str],
    ) -> str | None:
        if profile == "single_blockage_with_alternative":
            if forced_edges[0] not in initial_edges:
                return "Forced edge is not on the initial planned route for single_blockage_with_alternative"
            if not self._path_exists_after_block(
                forced_edges[0],
                target_node,
                blocked_doors=blocked_doors,
            ):
                return "Forced edge does not preserve an alternative route for single_blockage_with_alternative"
        elif profile == "single_blockage_dead_end":
            if forced_edges[0] not in initial_edges:
                return "Forced edge is not on the initial planned route for single_blockage_dead_end"
            if self._path_exists_after_block(
                forced_edges[0],
                target_node,
                blocked_doors=blocked_doors,
            ):
                return "Forced edge does not create dead-end behavior for single_blockage_dead_end"
        elif profile == "cascading_blockage":
            first_edge = forced_edges[0]
            second_edge = forced_edges[1]
            if first_edge not in initial_edges:
                return "Forced first cascading edge is not on the initial planned route"
            parsed_first = split_edge(first_edge)
            parsed_second = split_edge(second_edge)
            if parsed_first is None or parsed_second is None:
                return "Forced cascading edges must be valid edge keys in source->destination form"

            first_source, _ = parsed_first
            second_source, _ = parsed_second

            reroute_after_first = self._find_path_or_none(
                first_source,
                target_node,
                blocked_doors=blocked_doors,
                blocked_edges={first_edge},
            )
            if reroute_after_first is None:
                return "Forced first cascading edge does not allow reroute after initial blockage"

            rerouted_edges = path_edges(reroute_after_first)
            if second_edge not in rerouted_edges:
                return "Forced second cascading edge is not on rerouted path after first blockage"

            reroute_after_second = self._find_path_or_none(
                second_source,
                target_node,
                blocked_doors=blocked_doors,
                blocked_edges={first_edge, second_edge},
            )
            if reroute_after_second is None:
                return "Forced cascading plan does not preserve a second reroute after second blockage"

        return None

    def _build_single_blockage_plan(
        self,
        initial_path: list[str],
        target_node: str,
        *,
        blocked_doors: set[str],
        require_alternative: bool,
        restrict_to_checkable_edges: bool = False,
    ) -> tuple[list[str] | None, str]:
        initial_path_edges = path_edges(initial_path)
        candidate_edges = initial_path_edges
        if restrict_to_checkable_edges:
            candidate_edges = initial_path_edges[1:]

        if not candidate_edges:
            if restrict_to_checkable_edges:
                return None, "No checkable edge is available on initial route for single_blockage scenario"
            return None, "No edge is available on initial route for single_blockage scenario"

        for edge_key in candidate_edges:
            has_alternative = self._path_exists_after_block(
                edge_key,
                target_node,
                blocked_doors=blocked_doors,
            )
            if require_alternative and has_alternative:
                return [edge_key], "configured_single_blockage_with_alternative"
            if (not require_alternative) and (not has_alternative):
                return [edge_key], "configured_single_blockage_dead_end"

        if require_alternative:
            if restrict_to_checkable_edges:
                return None, "No checkable edge on initial route preserves an alternative path after blockage"
            return None, "No edge on initial route preserves an alternative path after blockage"

        if restrict_to_checkable_edges:
            return None, "No checkable bridge/cut-edge on initial route disconnects the target after blockage"
        return None, "No bridge/cut-edge on initial route disconnects the target after blockage"

    def _build_cascading_blockage_plan(
        self,
        initial_path: list[str],
        target_node: str,
        *,
        blocked_doors: set[str],
    ) -> tuple[list[str] | None, str]:
        initial_edges = path_edges(initial_path)
        for first_edge in initial_edges:
            first_parsed = split_edge(first_edge)
            if not first_parsed:
                continue

            first_source, _ = first_parsed
            first_blocked = {first_edge}
            reroute_after_first = self._find_path_or_none(
                first_source,
                target_node,
                blocked_doors=blocked_doors,
                blocked_edges=first_blocked,
            )
            if reroute_after_first is None:
                continue

            rerouted_edges = path_edges(reroute_after_first)
            for second_edge in rerouted_edges:
                if second_edge == first_edge:
                    continue

                second_parsed = split_edge(second_edge)
                if not second_parsed:
                    continue

                second_source, _ = second_parsed
                second_blocked = {first_edge, second_edge}
                reroute_after_second = self._find_path_or_none(
                    second_source,
                    target_node,
                    blocked_doors=blocked_doors,
                    blocked_edges=second_blocked,
                )
                if reroute_after_second is not None:
                    return [first_edge, second_edge], "configured_cascading_blockage_two_reroutes"

        return (
            None,
            "Unable to guarantee two sequential reroutes with surviving final path for cascading_blockage",
        )

    def _path_exists_after_block(
        self,
        edge_key: str,
        target_node: str,
        *,
        blocked_doors: set[str],
        additional_blocked_edges: set[str] | None = None,
    ) -> bool:
        parsed = split_edge(edge_key)
        if not parsed:
            return False

        source_node, _ = parsed
        blocked = set(additional_blocked_edges or set())
        blocked.add(edge_key)
        return (
            self._find_path_or_none(
                source_node,
                target_node,
                blocked_doors=blocked_doors,
                blocked_edges=blocked,
            )
            is not None
        )

    def _find_path_or_none(
        self,
        start_node: str,
        end_node: str,
        *,
        blocked_doors: set[str],
        blocked_edges: set[str] | None = None,
    ) -> list[str] | None:
        try:
            return self.topology_service.find_shortest_path(
                start_node=start_node,
                end_node=end_node,
                blocked_doors=blocked_doors,
                blocked_edges=blocked_edges or set(),
            )
        except Exception:
            return None

    @staticmethod
    def _error(result: ScenarioPlanResult, reason: str) -> ScenarioPlanResult:
        result.scenario_config_status = "error"
        result.scenario_config_reason = reason
        return result
