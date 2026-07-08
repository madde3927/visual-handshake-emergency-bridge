import json
import logging
import os
from collections import deque
from typing import Any

import requests


logger = logging.getLogger("middleware.topology_service")


CURRENT_HOUSE_GRAPH = {
    "main_entrance": {
        "connections": ["lobby"],
        "door_entity": "lock.front_sliding_doors",
        "light_entity": "light.main_entrance",
    },
    "lobby": {
        "connections": ["main_entrance", "unit_a_entrance"],
        "door_entity": None,
        "light_entity": "light.lobby",
    },
    "unit_a_entrance": {
        "connections": ["lobby", "unit_a_common_area"],
        "door_entity": "lock.unit_a_security_door",
        "light_entity": "light.unit_a_entrance",
    },
    "unit_a_common_area": {
        "connections": [
            "unit_a_entrance",
            "staff_room",
            "unit_a_corridor_north",
            "unit_a_corridor_south",
        ],
        "door_entity": None,
        "light_entity": "light.unit_a_common_area",
    },
    "staff_room": {
        "connections": ["unit_a_common_area"],
        "door_entity": "lock.staff_room_door",
        "light_entity": "light.staff_room",
    },
    "unit_a_corridor_north": {
        "connections": [
            "unit_a_common_area",
            "patient_room_101",
            "patient_room_102",
            "patient_room_103",
            "patient_room_104",
            "patient_room_105",
        ],
        "door_entity": None,
        "light_entity": "light.corridor_north",
    },
    "unit_a_corridor_south": {
        "connections": [
            "unit_a_common_area",
            "patient_room_106",
            "patient_room_107",
            "patient_room_108",
            "patient_room_109",
            "patient_room_110",
        ],
        "door_entity": None,
        "light_entity": "light.corridor_south",
    },
    "patient_room_101": {
        "connections": ["unit_a_corridor_north"],
        "door_entity": "lock.room_101_door",
        "light_entity": None,
    },
    "patient_room_102": {
        "connections": ["unit_a_corridor_north"],
        "door_entity": "lock.room_102_door",
        "light_entity": None,
    },
    "patient_room_103": {
        "connections": ["unit_a_corridor_north"],
        "door_entity": "lock.room_103_door",
        "light_entity": None,
    },
    "patient_room_104": {
        "connections": ["unit_a_corridor_north"],
        "door_entity": "lock.room_104_door",
        "light_entity": None,
    },
    "patient_room_105": {
        "connections": ["unit_a_corridor_north"],
        "door_entity": "lock.room_105_door",
        "light_entity": None,
    },
    "patient_room_106": {
        "connections": ["unit_a_corridor_south"],
        "door_entity": "lock.room_106_door",
        "light_entity": None,
    },
    "patient_room_107": {
        "connections": ["unit_a_corridor_south"],
        "door_entity": "lock.room_107_door",
        "light_entity": None,
    },
    "patient_room_108": {
        "connections": ["unit_a_corridor_south"],
        "door_entity": "lock.room_108_door",
        "light_entity": None,
    },
    "patient_room_109": {
        "connections": ["unit_a_corridor_south"],
        "door_entity": "lock.room_109_door",
        "light_entity": None,
    },
    "patient_room_110": {
        "connections": ["unit_a_corridor_south"],
        "door_entity": "lock.room_110_door",
        "light_entity": None,
    },
}


FLOOR_PLANS: dict[str, dict[str, dict[str, Any]]] = {
    "current_house_graph": CURRENT_HOUSE_GRAPH,
}

try:
    from floorplans import (
        HOSPITAL_RESCUE_GRAPH,
        NURSING_HOME_RESCUE_GRAPH,
    )

    FLOOR_PLANS["hospital"] = HOSPITAL_RESCUE_GRAPH
    FLOOR_PLANS["nursing_home"] = NURSING_HOME_RESCUE_GRAPH
except Exception as exc:
    logger.warning(
        "Additional floor plans unavailable (%s). Only current_house_graph will be available.",
        exc,
    )


class TopologyService:
    def __init__(self) -> None:
        self.ha_url = os.getenv("HA_URL", "http://host.docker.internal:8123")
        self.ha_token = os.getenv("HA_TOKEN", "")
        self.floor_plan_id = "current_house_graph"
        self.graph = CURRENT_HOUSE_GRAPH

        requested_floor_plan = (
            os.getenv("TOPOLOGY_FLOOR_PLAN", "current_house_graph").strip().lower()
            or "current_house_graph"
        )
        self.set_floor_plan(requested_floor_plan)

    def set_floor_plan(self, floor_plan_id: str) -> None:
        normalized = floor_plan_id.strip().lower()
        if normalized not in FLOOR_PLANS:
            available = ", ".join(sorted(FLOOR_PLANS.keys()))
            raise ValueError(
                f"Unknown floor_plan_id '{floor_plan_id}'. Available: {available}"
            )

        self.floor_plan_id = normalized
        self.graph = FLOOR_PLANS[normalized]
        logger.info("Using topology floor plan: %s", self.floor_plan_id)

    def get_floor_plan_id(self) -> str:
        return self.floor_plan_id

    def get_available_floor_plans(self) -> list[str]:
        return sorted(FLOOR_PLANS.keys())

    def plan_route(
        self,
        start_node: str,
        end_node: str,
        blocked_doors: set[str] | None = None,
        blocked_edges: set[str] | None = None,
        apply_route_actions: bool = False,
    ) -> dict[str, Any]:
        path = self.find_shortest_path(
            start_node,
            end_node,
            blocked_doors=blocked_doors,
            blocked_edges=blocked_edges,
        )
        doors, lights = self.extract_entities_for_path(path)
        responses: dict[str, Any] = {}

        if apply_route_actions and self.ha_token:
            logger.info(
                "Route actions enabled: attempting HA route preparation with doors=%s lights=%s",
                doors,
                lights,
            )
            self._safe_logbook(
                "Middleware route preparation",
                f"Preparing route {start_node} -> {end_node}. Attempting to unlock doors and turn on lights for selected path.",
            )
            if doors:
                logger.info("Attempting HA lock.unlock for route doors: %s", doors)
                responses["locks_unlock"] = self._safe_call_service(
                    "lock", "unlock", doors
                )
                self._safe_logbook(
                    "Middleware door action",
                    f"Requested unlock for route doors: {', '.join(doors)}",
                )
            if lights:
                logger.info("Attempting HA light.turn_on for route lights: %s", lights)
                responses["lights_turn_on"] = self._safe_call_service(
                    "light", "turn_on", lights
                )
                self._safe_logbook(
                    "Middleware light action",
                    f"Requested turn_on for route lights: {', '.join(lights)}",
                )
        elif apply_route_actions and not self.ha_token:
            logger.info(
                "Route actions enabled but HA_TOKEN is empty; skipping HA unlock/light service calls"
            )

        required_doors_by_edge = self.get_required_doors_by_edge(path)

        return {
            "floor_plan_id": self.floor_plan_id,
            "start_node": start_node,
            "end_node": end_node,
            "path": path,
            "waypoints": path,
            "doors": doors,
            "lights": lights,
            "required_doors_by_edge": required_doors_by_edge,
            "blocked_doors": sorted(list(blocked_doors or set())),
            "blocked_edges": sorted(list(blocked_edges or set())),
            "apply_route_actions": apply_route_actions,
            "responses": responses,
        }

    def find_shortest_path(
        self,
        start_node: str,
        end_node: str,
        blocked_doors: set[str] | None = None,
        blocked_edges: set[str] | None = None,
    ) -> list[str]:
        blocked = blocked_doors or set()
        blocked_edge_set = blocked_edges or set()
        if start_node not in self.graph:
            raise ValueError(f"Unknown start node: {start_node}")
        if end_node not in self.graph:
            raise ValueError(f"Unknown end node: {end_node}")

        queue: deque[list[str]] = deque([[start_node]])
        visited = {start_node}

        while queue:
            path = queue.popleft()
            node = path[-1]
            if node == end_node:
                return path

            for neighbor in self.graph[node].get("connections", []):
                edge_key = f"{node}->{neighbor}"
                if edge_key in blocked_edge_set:
                    continue
                neighbor_door = self.graph[neighbor].get("door_entity")
                if neighbor_door and neighbor_door in blocked and neighbor != end_node:
                    continue
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(path + [neighbor])

        raise ValueError(f"No path found from {start_node} to {end_node}")

    def extract_entities_for_path(self, path: list[str]) -> tuple[list[str], list[str]]:
        door_entities: list[str] = []
        light_entities: list[str] = []
        seen_doors: set[str] = set()
        seen_lights: set[str] = set()

        for node in path:
            node_data = self.graph[node]
            door_entity = node_data.get("door_entity")
            light_entity = node_data.get("light_entity")

            if door_entity and door_entity not in seen_doors:
                seen_doors.add(door_entity)
                door_entities.append(door_entity)

            if light_entity and light_entity not in seen_lights:
                seen_lights.add(light_entity)
                light_entities.append(light_entity)

        return door_entities, light_entities

    def get_required_doors_by_edge(self, path: list[str]) -> dict[str, str]:
        required: dict[str, str] = {}
        for i in range(len(path) - 1):
            current_node = path[i]
            next_node = path[i + 1]
            if next_node not in self.graph[current_node].get("connections", []):
                continue

            required_door = self.graph[next_node].get("door_entity")
            if required_door:
                required[f"{current_node}->{next_node}"] = required_door

        return required

    def edge_has_door(self, current_node: str, next_node: str) -> bool:
        if current_node not in self.graph:
            return False
        if next_node not in self.graph[current_node].get("connections", []):
            return False
        return bool(self.graph[next_node].get("door_entity"))

    def get_node_degree(self, node: str) -> int:
        if node not in self.graph:
            return 0
        return len(self.graph[node].get("connections", []))

    def edge_visual_metadata(self, current_node: str, next_node: str) -> dict[str, Any]:
        has_door_destination_semantics = self.edge_has_door(current_node, next_node)

        if current_node not in self.graph:
            return {
                "has_door_destination_semantics": has_door_destination_semantics,
                "visual_has_door": has_door_destination_semantics,
                "visual_edge_type": "door" if has_door_destination_semantics else "doorless",
                "source_has_door_entity": False,
                "source_degree": 0,
                "source_leaf_private_like": False,
            }

        source_has_door_entity = bool(self.graph[current_node].get("door_entity"))
        source_degree = self.get_node_degree(current_node)
        source_leaf_private_like = source_has_door_entity and source_degree == 1
        visual_has_door = has_door_destination_semantics or source_leaf_private_like

        return {
            "has_door_destination_semantics": has_door_destination_semantics,
            "visual_has_door": visual_has_door,
            "visual_edge_type": "door" if visual_has_door else "doorless",
            "source_has_door_entity": source_has_door_entity,
            "source_degree": source_degree,
            "source_leaf_private_like": source_leaf_private_like,
        }

    def _call_service(self, domain: str, service: str, entities: list[str]) -> Any:
        url = f"{self.ha_url}/api/services/{domain}/{service}"
        headers = {
            "Authorization": f"Bearer {self.ha_token}",
            "Content-Type": "application/json",
        }
        response = requests.post(
            url,
            headers=headers,
            json={"entity_id": entities},
            timeout=20,
        )
        response.raise_for_status()

        try:
            return response.json()
        except json.JSONDecodeError:
            return response.text

    def _safe_call_service(self, domain: str, service: str, entities: list[str]) -> Any:
        try:
            return self._call_service(domain, service, entities)
        except requests.RequestException as exc:
            logger.warning(
                "HA service call failed: %s/%s entities=%s error=%s",
                domain,
                service,
                entities,
                exc,
            )
            return {"error": str(exc), "domain": domain, "service": service}

    def _safe_logbook(self, name: str, message: str) -> None:
        if not self.ha_token:
            return

        url = f"{self.ha_url}/api/services/logbook/log"
        headers = {
            "Authorization": f"Bearer {self.ha_token}",
            "Content-Type": "application/json",
        }
        payload = {"name": name, "message": message}
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=20)
            response.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("HA logbook entry failed: name=%s error=%s", name, exc)
