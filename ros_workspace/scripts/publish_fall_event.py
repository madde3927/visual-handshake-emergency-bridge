#!/usr/bin/env python3
import argparse
import base64
import json
import os
import sys
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


def _load_payload(payload_b64: str, payload_file: str) -> str:
    if payload_b64:
        try:
            decoded = base64.b64decode(payload_b64, validate=True)
        except Exception as exc:
            raise RuntimeError(f"Invalid FALL_PAYLOAD_B64: {exc}") from exc
        text = decoded.decode("utf-8")
        if not text:
            raise RuntimeError("Decoded FALL_PAYLOAD_B64 payload is empty")
        return text

    if payload_file:
        if not os.path.isfile(payload_file):
            raise RuntimeError(f"Payload file not found: {payload_file}")
        with open(payload_file, "r", encoding="utf-8") as handle:
            text = handle.read().strip()
        if not text:
            raise RuntimeError("Payload file is empty")
        return text

    raise RuntimeError("Provide FALL_PAYLOAD_B64 or FALL_PAYLOAD_FILE")


def _wait_for_subscriber(node: Node, topic: str, timeout_s: float) -> int:
    timeout_s = max(0.0, timeout_s)
    deadline = time.monotonic() + timeout_s
    subscribers = node.count_subscribers(topic)

    while subscribers == 0 and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
        subscribers = node.count_subscribers(topic)

    return subscribers


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish one /fall_detected message")
    parser.add_argument("--topic", default="/fall_detected")
    parser.add_argument("--payload-b64", default=os.getenv("FALL_PAYLOAD_B64", ""))
    parser.add_argument("--payload-file", default=os.getenv("FALL_PAYLOAD_FILE", ""))
    parser.add_argument("--subscriber-wait-timeout", type=float, default=3.0)
    parser.add_argument("--post-publish-wait", type=float, default=0.5)
    parser.add_argument("--require-subscriber", action="store_true")
    args = parser.parse_args()

    try:
        payload = _load_payload(args.payload_b64.strip(), args.payload_file.strip())
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}), file=sys.stderr)
        return 2

    rclpy.init(args=None)
    node = rclpy.create_node("fall_event_one_shot_publisher")

    try:
        publisher = node.create_publisher(String, args.topic, 10)
        subscriber_count = _wait_for_subscriber(node, args.topic, args.subscriber_wait_timeout)

        if args.require_subscriber and subscriber_count == 0:
            raise RuntimeError(
                f"No subscribers detected on {args.topic} within {args.subscriber_wait_timeout:.1f}s"
            )

        msg = String()
        msg.data = payload
        publisher.publish(msg)

        remaining = max(0.0, args.post_publish_wait)
        if remaining > 0.0:
            deadline = time.monotonic() + remaining
            while time.monotonic() < deadline:
                rclpy.spin_once(node, timeout_sec=0.05)

        print(
            json.dumps(
                {
                    "status": "ok",
                    "topic": args.topic,
                    "payload_length": len(payload),
                    "subscriber_count": subscriber_count,
                }
            )
        )
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}), file=sys.stderr)
        return 1
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    sys.exit(main())
