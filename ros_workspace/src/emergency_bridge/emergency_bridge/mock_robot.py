import threading
import time
import os
import random
from pathlib import Path

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class SimRobotNode(Node):
    def __init__(self) -> None:
        super().__init__("mock_robot")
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

        self.publish_status("Idle")
        self.get_logger().info("SimRobotNode started. Waiting for goals on /navigate_to_pose")
        self.get_logger().info(
            f"Transition image source mode: {self.transition_image_source} (dataset root={self.transition_dataset_root})"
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
        raw = msg.data.strip()
        parts = raw.split("|", 3)
        if len(parts) not in {3, 4}:
            self.get_logger().warn(f"Invalid transition check request payload: {raw}")
            return

        current_node, next_node, required_transition = parts[:3]
        has_door = False
        if len(parts) == 4:
            has_door = parts[3].strip().lower() in {"true", "1", "yes", "y"}
        if self.current_waypoint != current_node:
            self.get_logger().warn(
                f"Transition check request for {current_node} while robot at {self.current_waypoint}; ignoring"
            )
            return

        self.get_logger().info(
            f"Capturing mock transition image at {current_node} for transition {required_transition} (has_door={has_door})"
        )
        image_ref = None
        if self.transition_image_source == "dataset":
            image_ref = self._next_dataset_image_ref()

        if not image_ref:
            image_ref = f"mock_image://{required_transition}/{int(time.time())}.jpg"

        response = String()
        response.data = f"{current_node}|{next_node}|{required_transition}|{image_ref}"
        self.transition_check_image_publisher.publish(response)
        self.get_logger().info(
            f"Published transition check image for {required_transition}: {image_ref}"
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
