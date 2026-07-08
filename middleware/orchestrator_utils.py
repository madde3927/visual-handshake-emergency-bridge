"""Small parsing and route-edge helpers shared by orchestration modules."""

from __future__ import annotations

from typing import Any


def parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    lowered = str(value).strip().lower()
    if lowered in {"1", "true", "yes", "y", "on"}:
        return True
    if lowered in {"0", "false", "no", "n", "off"}:
        return False
    return default


def parse_int(value: Any, default: int) -> int:
    try:
        return int(str(value).strip())
    except Exception:
        return default


def split_edge(edge_key: str) -> tuple[str, str] | None:
    if "->" not in edge_key:
        return None
    left, right = edge_key.split("->", 1)
    left = left.strip()
    right = right.strip()
    if not left or not right:
        return None
    return left, right


def path_edges(path: list[str]) -> list[str]:
    return [f"{path[i]}->{path[i + 1]}" for i in range(len(path) - 1)]
