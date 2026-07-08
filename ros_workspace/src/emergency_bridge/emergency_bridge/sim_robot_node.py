import json
import os
import random
import threading
import time
import hashlib
from pathlib import Path
from typing import Any

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class SimRobotNode(Node):
    def __init__(self) -> None:
        super().__init__("sim_robot_node")
        self.goal_subscriber = self.create_subscription(
            String, "/navigate_to_pose", self.on_navigation_goal, 10
        )
        self.transition_check_request_subscriber = self.create_subscription(
            String, "/orchestrator/transition_check_request", self.on_transition_check_request, 10
        )
        self.status_publisher = self.create_publisher(String, "/robot_status", 10)
        self.emergency_publisher = self.create_publisher(String, "/emergency/status", 10)
        self.fall_publisher = self.create_publisher(String, "/fall_detected", 10)
        self.waypoint_arrived_publisher = self.create_publisher(
            String, "/robot/waypoint_arrived", 10
        )
        self.transition_check_image_publisher = self.create_publisher(
            String, "/robot/transition_check_image", 10
        )
        self.emit_fall_on_arrival = os.getenv("MOCK_EMIT_FALL_ON_ARRIVAL", "false").lower() == "true"
        self.transition_image_source = (
            os.getenv("MOCK_TRANSITION_IMAGE_SOURCE")
            or os.getenv("MOCK_DOOR_IMAGE_SOURCE", "dataset")
        ).strip().lower()
        self.transition_dataset_root = (
            os.getenv("MOCK_TRANSITION_DATASET_IMAGE_ROOT")
            or os.getenv("MOCK_DOOR_DATASET_IMAGE_ROOT", "/dataset/images")
        ).strip().rstrip("/")
        self.transition_annotations_path = (
            os.getenv("MOCK_TRANSITION_ANNOTATIONS_PATH")
            or os.getenv("MOCK_DOOR_ANNOTATIONS_PATH", "/dataset/annotations.json")
        ).strip()
        transition_exts = os.getenv(
            "MOCK_TRANSITION_DATASET_EXTENSIONS",
            os.getenv("MOCK_DOOR_DATASET_EXTENSIONS", ".png,.jpg,.jpeg,.webp"),
        )
        self.transition_dataset_exts = tuple(
            item.strip().lower()
            for item in transition_exts.split(",")
            if item.strip()
        )
        self._rng = random.Random()
        self._state_lock = threading.Lock()
        self._is_busy = False
        self.current_waypoint = "unknown"
        self._image_pools: dict[str, list[dict[str, Any]]] = {
            "door_passable": [],
            "door_blocked": [],
            "doorless_passable": [],
            "doorless_blocked": [],
        }

        self._load_transition_annotations()

        self.publish_status("Idle")
        self.get_logger().info("SimRobotNode started. Waiting for goals on /navigate_to_pose")
        self.get_logger().info(
            f"Transition image source mode: {self.transition_image_source} (dataset root={self.transition_dataset_root})"
        )
        loaded_count = sum(len(v) for v in self._image_pools.values())
        if loaded_count > 0:
            self.get_logger().info(
                f"Loaded image pools: door_passable={len(self._image_pools['door_passable'])} "
                f"door_blocked={len(self._image_pools['door_blocked'])} "
                f"doorless_passable={len(self._image_pools['doorless_passable'])} "
                f"doorless_blocked={len(self._image_pools['doorless_blocked'])}"
            )

    def _next_dataset_image_ref(self) -> str | None:
        dataset_dir = Path(self.transition_dataset_root)
        if not dataset_dir.exists() or not dataset_dir.is_dir():
            return None

        image_files = [
            p for p in dataset_dir.iterdir()
            if p.is_file() and p.suffix.lower() in self.transition_dataset_exts
        ]
        if not image_files:
            return None

        return str(self._rng.choice(image_files))

    def _parse_bool(self, value: Any, default: bool = False) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return default
        lowered = str(value).strip().lower()
        if lowered in {"1", "true", "yes", "y", "on"}:
            return True
        if lowered in {"0", "false", "no", "n", "off"}:
            return False
        return default

    def _parse_int(self, value: Any, default: int = 0) -> int:
        try:
            return int(str(value).strip())
        except Exception:
            return default

    def _load_transition_annotations(self) -> None:
        annotations_path = Path(self.transition_annotations_path)
        if not annotations_path.exists() or not annotations_path.is_file():
            self.get_logger().warn(
                f"Annotations file not found: {annotations_path}. Falling back to random dataset sampling."
            )
            return

        try:
            annotations = json.loads(annotations_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self.get_logger().warn(
                f"Failed to load annotations from {annotations_path}: {exc}. Falling back to random dataset sampling."
            )
            return

        if not isinstance(annotations, dict):
            self.get_logger().warn(
                f"Annotations file has unexpected format: {annotations_path}. Falling back to random dataset sampling."
            )
            return

        dataset_root = Path(self.transition_dataset_root)
        pools: dict[str, list[dict[str, Any]]] = {
            "door_passable": [],
            "door_blocked": [],
            "doorless_passable": [],
            "doorless_blocked": [],
        }

        for filename, annotation in annotations.items():
            if not isinstance(annotation, dict):
                continue

            blocker_type = str(annotation.get("blocker_type", "")).strip() or "None"
            is_passable = annotation.get("is_passable")
            is_transition_area = annotation.get("is_transition_area")
            if not isinstance(is_passable, bool):
                continue
            if not isinstance(is_transition_area, bool):
                continue

            image_path = dataset_root / filename
            if not image_path.exists() or not image_path.is_file():
                continue

            image_ref = str(image_path)
            entry = {
                "image_ref": image_ref,
                "ground_truth_passable": is_passable,
                "ground_truth_blocker_type": blocker_type,
                "is_transition_area": is_transition_area,
            }

            if blocker_type == "Door" and is_passable:
                pools["door_passable"].append(entry)
            elif blocker_type == "Door" and not is_passable:
                pools["door_blocked"].append(entry)
            elif is_transition_area and blocker_type != "Door" and is_passable:
                pools["doorless_passable"].append(entry)
            elif is_transition_area and blocker_type != "Door" and not is_passable:
                pools["doorless_blocked"].append(entry)

        self._image_pools = pools

    def _parse_transition_check_request(self, raw_payload: str) -> dict[str, Any] | None:
        payload_text = raw_payload.strip()
        if not payload_text:
            return None

        if payload_text.startswith("{"):
            try:
                parsed = json.loads(payload_text)
                if isinstance(parsed, dict):
                    current_node = str(parsed.get("current_node", "")).strip()
                    next_node = str(parsed.get("next_node", "")).strip()
                    required_transition = str(parsed.get("required_transition", "")).strip()
                    if current_node and next_node and required_transition:
                        return {
                            "current_node": current_node,
                            "next_node": next_node,
                            "required_transition": required_transition,
                            "has_door_destination_semantics": self._parse_bool(parsed.get("has_door_destination_semantics")),
                            "visual_has_door": self._parse_bool(parsed.get("visual_has_door")),
                            "visual_edge_type": str(parsed.get("visual_edge_type", "doorless")).strip().lower() or "doorless",
                            "desired_passable": self._parse_bool(parsed.get("desired_passable"), True),
                            "event_index": self._parse_int(parsed.get("event_index"), 0),
                            "scenario_id": str(parsed.get("scenario_id", "")).strip(),
                            "scenario_name": str(parsed.get("scenario_name", "")).strip(),
                            "scenario_profile": str(parsed.get("scenario_profile", "")).strip(),
                            "floor_plan_id": str(parsed.get("floor_plan_id", "")).strip(),
                            "image_selection_seed": self._parse_int(parsed.get("image_selection_seed"), 0),
                        }
            except json.JSONDecodeError:
                pass

        parts = payload_text.split("|", 3)
        if len(parts) not in {3, 4}:
            return None

        current_node, next_node, required_transition = parts[:3]
        has_door = False
        if len(parts) == 4:
            has_door = parts[3].strip().lower() in {"true", "1", "yes", "y"}

        return {
            "current_node": current_node,
            "next_node": next_node,
            "required_transition": required_transition,
            "has_door_destination_semantics": has_door,
            "visual_has_door": has_door,
            "visual_edge_type": "door" if has_door else "doorless",
            "desired_passable": True,
            "event_index": 0,
            "scenario_id": "",
            "scenario_name": "",
            "scenario_profile": "",
            "floor_plan_id": "",
            "image_selection_seed": 0,
        }

    def _select_transition_image(
        self,
        visual_edge_type: str,
        desired_passable: bool,
        image_selection_seed: int,
        required_transition: str,
        event_index: int,
        scenario_id: str,
    ) -> dict[str, Any]:
        edge_type = "door" if visual_edge_type == "door" else "doorless"
        pool_key = f"{edge_type}_{'passable' if desired_passable else 'blocked'}"
        pool = self._image_pools.get(pool_key, [])
        if not pool:
            return {
                "image_ref": None,
                "image_pool": pool_key,
                "image_selection_effective_seed": None,
                "ground_truth_passable": None,
                "ground_truth_blocker_type": None,
            }

        seed_material = (
            f"{image_selection_seed}|{scenario_id}|{required_transition}|{event_index}|{pool_key}"
        )
        digest = hashlib.sha256(seed_material.encode("utf-8")).hexdigest()
        effective_seed = int(digest[:16], 16)
        seeded_rng = random.Random(effective_seed)
        selected = seeded_rng.choice(pool)

        return {
            "image_ref": selected.get("image_ref"),
            "image_pool": pool_key,
            "image_selection_effective_seed": effective_seed,
            "ground_truth_passable": selected.get("ground_truth_passable"),
            "ground_truth_blocker_type": selected.get("ground_truth_blocker_type"),
        }

    def publish_status(self, status: str) -> None:
        msg = String()
        msg.data = status
        self.status_publisher.publish(msg)
        self.get_logger().info(f"Robot status: {status}")

    def on_navigation_goal(self, msg: String) -> None:
        with self._state_lock:
            if self._is_busy:
                self.get_logger().warn("Received goal while busy. Ignoring new goal.")
                return
            self._is_busy = True

        target_waypoint = msg.data.strip()
        self.get_logger().info(f"Received navigation goal: {target_waypoint}")
        worker = threading.Thread(target=self.execute_navigation_goal, args=(target_waypoint,), daemon=True)
        worker.start()

    def execute_navigation_goal(self, target_waypoint: str) -> None:
        try:
            self.publish_status("Busy")
            self.get_logger().info(f"Driving to Waypoint 1: {target_waypoint}")
            time.sleep(0.1)
            self.get_logger().info("Arrived.")
            self.current_waypoint = target_waypoint

            self.publish_status("Idle")
            with self._state_lock:
                self._is_busy = False

            arrived = String()
            arrived.data = target_waypoint
            self.waypoint_arrived_publisher.publish(arrived)
            self.get_logger().info(f"Published waypoint arrival: {target_waypoint}")

            if self.emit_fall_on_arrival:
                emergency = String()
                emergency.data = "FALL_DETECTED"
                self.emergency_publisher.publish(emergency)
                self.fall_publisher.publish(emergency)
                self.get_logger().info("Published FALL_DETECTED on /fall_detected and /emergency/status")
        except Exception as exc:
            self.get_logger().error(f"Navigation execution failed: {exc}")
            self.publish_status("Idle")
            with self._state_lock:
                self._is_busy = False

    def on_transition_check_request(self, msg: String) -> None:
        parsed = self._parse_transition_check_request(msg.data)
        if not parsed:
            self.get_logger().warn(f"Invalid transition check request payload: {msg.data.strip()}")
            return

        current_node = parsed["current_node"]
        next_node = parsed["next_node"]
        required_transition = parsed["required_transition"]
        has_door_destination_semantics = parsed["has_door_destination_semantics"]
        visual_has_door = parsed["visual_has_door"]
        visual_edge_type = parsed["visual_edge_type"]
        desired_passable = parsed["desired_passable"]
        event_index = parsed["event_index"]
        scenario_id = parsed["scenario_id"]
        scenario_name = parsed["scenario_name"]
        scenario_profile = parsed["scenario_profile"]
        floor_plan_id = parsed["floor_plan_id"]
        image_selection_seed = parsed["image_selection_seed"]

        if self.current_waypoint != current_node:
            self.get_logger().warn(
                f"Transition check request for {current_node} while robot at {self.current_waypoint}; ignoring"
            )
            return

        self.get_logger().info(
            f"Capturing transition image at {current_node} for {required_transition} "
            f"(edge_type={visual_edge_type} desired_passable={desired_passable} seed={image_selection_seed})"
        )

        image_ref = None
        selected_image_info: dict[str, Any] = {
            "image_pool": None,
            "image_selection_effective_seed": None,
            "ground_truth_passable": None,
            "ground_truth_blocker_type": None,
        }

        if self.transition_image_source == "dataset":
            selected_image_info = self._select_transition_image(
                visual_edge_type=visual_edge_type,
                desired_passable=desired_passable,
                image_selection_seed=image_selection_seed,
                required_transition=required_transition,
                event_index=event_index,
                scenario_id=scenario_id,
            )
            image_ref = selected_image_info.get("image_ref")

        if not image_ref:
            image_ref = f"mock_image://{required_transition}/{int(time.time())}.jpg"
            selected_image_info["ground_truth_passable"] = None
            selected_image_info["ground_truth_blocker_type"] = None

        response = String()
        response_payload = {
            "current_node": current_node,
            "next_node": next_node,
            "required_transition": required_transition,
            "image_ref": image_ref,
            "has_door_destination_semantics": has_door_destination_semantics,
            "visual_has_door": visual_has_door,
            "visual_edge_type": visual_edge_type,
            "desired_passable": desired_passable,
            "event_index": event_index,
            "scenario_id": scenario_id,
            "scenario_name": scenario_name,
            "scenario_profile": scenario_profile,
            "floor_plan_id": floor_plan_id,
            "image_pool": selected_image_info.get("image_pool"),
            "image_selection_seed": image_selection_seed,
            "image_selection_effective_seed": selected_image_info.get("image_selection_effective_seed"),
            "ground_truth_passable": selected_image_info.get("ground_truth_passable"),
            "ground_truth_blocker_type": selected_image_info.get("ground_truth_blocker_type"),
        }
        response.data = json.dumps(response_payload, separators=(",", ":"))
        self.transition_check_image_publisher.publish(response)
        self.get_logger().info(
            f"Published transition check image for {required_transition}: {image_ref} "
            f"(pool={response_payload.get('image_pool')} gt_passable={response_payload.get('ground_truth_passable')})"
        )


def main() -> None:
    rclpy.init()
    node = SimRobotNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
