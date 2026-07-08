#!/usr/bin/env python3
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Iterable

import pandas as pd


# Change this path as needed.
CSV_PATH = "dataset/evaluation_results/recalculated_summary.csv"
OUTPUT_CSV_PATH = "dataset/evaluation_results/aggregated_benchmark_results.csv"


GROUP_BY_COLUMNS = ["provider_model", "prompt_version"]

# Explicit display order for prompt versions in output.
PROMPT_VERSION_ORDER = ["v7", "v8", "v9", "v10"]

# Keep old-schema latency fallback consistent with master recalculation behavior.
DEFAULT_MAX_OLD_GAP_MS = 300_000.0

OVERALL_METRICS = [
    "overall_samples",
    "overall_tp",
    "overall_fp",
    "overall_tn",
    "overall_fn",
    "overall_accuracy",
    "overall_fpr",
    "overall_latency_ms_avg",
]

DOOR_METRICS = [
    "door_samples",
    "door_tp",
    "door_fp",
    "door_tn",
    "door_fn",
    "door_accuracy",
    "door_fpr",
    "door_latency_ms_avg",
]

DOORLESS_METRICS = [
    "doorless_samples",
    "doorless_tp",
    "doorless_fp",
    "doorless_tn",
    "doorless_fn",
    "doorless_accuracy",
    "doorless_fpr",
    "doorless_latency_ms_avg",
]

ALL_METRICS = OVERALL_METRICS + DOOR_METRICS + DOORLESS_METRICS

COUNT_COLUMNS = [
    "overall_samples",
    "overall_tp",
    "overall_fp",
    "overall_tn",
    "overall_fn",
    "door_samples",
    "door_tp",
    "door_fp",
    "door_tn",
    "door_fn",
    "doorless_samples",
    "doorless_tp",
    "doorless_fp",
    "doorless_tn",
    "doorless_fn",
]

LATENCY_COLUMNS = [
    "overall_latency_ms_avg",
    "door_latency_ms_avg",
    "doorless_latency_ms_avg",
]

RATE_COLUMNS = [
    "overall_accuracy",
    "overall_fpr",
    "overall_recall",
    "door_accuracy",
    "door_fpr",
    "doorless_accuracy",
    "doorless_fpr",
]

LATENCY_DISTRIBUTION_COLUMNS = [
    "overall_latency_median_s",
    "overall_latency_p95_s",
    "overall_latency_max_s",
]


def _require_columns(df: pd.DataFrame, required_columns: Iterable[str]) -> None:
    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        missing_text = ", ".join(missing)
        raise ValueError(f"Input CSV is missing required columns: {missing_text}")


def _to_markdown_table(df: pd.DataFrame) -> str:
    """Create a markdown table without requiring optional tabulate dependency."""
    headers = list(df.columns)
    rows = [[str(value) for value in row] for row in df.itertuples(index=False, name=None)]

    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join(["---"] * len(headers)) + " |"
    body_lines = ["| " + " | ".join(row) + " |" for row in rows]

    return "\n".join([header_line, separator_line] + body_lines)


def _parse_iso8601(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _parse_float(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if text:
            try:
                return float(text)
            except ValueError:
                return None
    return None


def _resolve_dataset_path(raw_path: str, repo_root: Path) -> Path:
    raw = (raw_path or "").strip()
    if not raw:
        return Path("")

    path_candidate = Path(raw)
    if path_candidate.is_absolute() and path_candidate.exists():
        return path_candidate

    normalized = raw.replace("\\", "/")
    if normalized.startswith("/dataset/"):
        return repo_root / "dataset" / normalized[len("/dataset/") :]
    if normalized.startswith("dataset/"):
        return repo_root / normalized
    if normalized.startswith("/"):
        return repo_root / normalized.lstrip("/")
    return repo_root / normalized


def _bounded_old_latency(delta_ms: float, valid_old_latencies: list[float], max_old_gap_ms: float) -> float:
    if 0.0 <= delta_ms <= max_old_gap_ms:
        return delta_ms
    if valid_old_latencies:
        return sum(valid_old_latencies) / len(valid_old_latencies)
    return 0.0


def _extract_run_latencies_ms(jsonl_file: Path, max_old_gap_ms: float) -> list[float]:
    if not jsonl_file.exists():
        return []

    latencies: list[float] = []
    old_valid_latencies: list[float] = []
    pending_old_timestamp: datetime | None = None

    with jsonl_file.open("r", encoding="utf-8", errors="replace") as file_obj:
        for raw_line in file_obj:
            line = raw_line.strip()
            if not line:
                continue

            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue

            if not isinstance(payload, dict):
                continue

            current_ts = _parse_iso8601(payload.get("timestamp_utc"))
            has_latency_key = "latency_ms" in payload

            if has_latency_key:
                latency_ms = _parse_float(payload.get("latency_ms"))
                if latency_ms is not None:
                    latencies.append(latency_ms)

                if pending_old_timestamp is not None and current_ts is not None:
                    delta_ms = max((current_ts - pending_old_timestamp).total_seconds() * 1000.0, 0.0)
                    normalized_ms = _bounded_old_latency(delta_ms, old_valid_latencies, max_old_gap_ms)
                    latencies.append(normalized_ms)
                    old_valid_latencies.append(normalized_ms)
                    pending_old_timestamp = None

                continue

            # Old schema fallback: latency is time delta to next timestamp.
            if current_ts is not None:
                if pending_old_timestamp is not None:
                    delta_ms = max((current_ts - pending_old_timestamp).total_seconds() * 1000.0, 0.0)
                    normalized_ms = _bounded_old_latency(delta_ms, old_valid_latencies, max_old_gap_ms)
                    latencies.append(normalized_ms)
                    old_valid_latencies.append(normalized_ms)
                pending_old_timestamp = current_ts

    # Old-schema final-row edge case.
    if pending_old_timestamp is not None:
        tail_ms = (sum(old_valid_latencies) / len(old_valid_latencies)) if old_valid_latencies else 0.0
        latencies.append(tail_ms)

    return latencies


def _compute_group_latency_distribution(df: pd.DataFrame, repo_root: Path, max_old_gap_ms: float) -> pd.DataFrame:
    rows: list[dict[str, object]] = []

    for (provider_model, prompt_version), group in df.groupby(GROUP_BY_COLUMNS, dropna=False):
        pooled_latencies_ms: list[float] = []

        for _, run_row in group.iterrows():
            jsonl_raw_path = str(run_row.get("jsonl_path", ""))
            jsonl_path = _resolve_dataset_path(jsonl_raw_path, repo_root)
            pooled_latencies_ms.extend(_extract_run_latencies_ms(jsonl_path, max_old_gap_ms))

        if pooled_latencies_ms:
            series = pd.Series(pooled_latencies_ms, dtype="float64")
            median_s = round(float(series.median()) / 1000.0, 2)
            p95_s = round(float(series.quantile(0.95)) / 1000.0, 2)
            max_s = round(float(series.max()) / 1000.0, 2)
        else:
            median_s = float("nan")
            p95_s = float("nan")
            max_s = float("nan")

        rows.append(
            {
                "provider_model": provider_model,
                "prompt_version": prompt_version,
                "overall_latency_median_s": median_s,
                "overall_latency_p95_s": p95_s,
                "overall_latency_max_s": max_s,
            }
        )

    return pd.DataFrame(rows)


def main() -> None:
    csv_file = Path(CSV_PATH)
    if not csv_file.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_file}")

    output_csv_file = Path(OUTPUT_CSV_PATH)
    output_csv_file.parent.mkdir(parents=True, exist_ok=True)

    # Expected for default path: <repo>/dataset/evaluation_results/recalculated_summary.csv
    repo_root = csv_file.resolve().parents[2]

    df = pd.read_csv(csv_file)
    _require_columns(df, GROUP_BY_COLUMNS + ALL_METRICS + ["jsonl_path"])

    # Ensure metric columns are numeric before aggregation.
    for metric_col in ALL_METRICS:
        df[metric_col] = pd.to_numeric(df[metric_col], errors="coerce")

    # Recall is averaged at run level within each provider_model/prompt_version group.
    recall_denominator = df["overall_tp"] + df["overall_fn"]
    df["overall_recall"] = (df["overall_tp"] / recall_denominator).where(recall_denominator != 0, 0.0)

    grouped = (
        df.groupby(GROUP_BY_COLUMNS, dropna=False)[ALL_METRICS + ["overall_recall"]]
        .mean()
        .reset_index()
        .reset_index(drop=True)
    )

    latency_distribution = _compute_group_latency_distribution(
        df=df,
        repo_root=repo_root,
        max_old_gap_ms=DEFAULT_MAX_OLD_GAP_MS,
    )
    grouped = grouped.merge(latency_distribution, on=GROUP_BY_COLUMNS, how="left")

    # Sort rows by prompt version order first, then provider model.
    grouped["prompt_version"] = pd.Categorical(
        grouped["prompt_version"],
        categories=PROMPT_VERSION_ORDER,
        ordered=True,
    )
    grouped = grouped.sort_values(["prompt_version", "provider_model"]).reset_index(drop=True)
    grouped["prompt_version"] = grouped["prompt_version"].astype(str)

    # Count-like metrics: keep one decimal place as averaged counts.
    grouped[COUNT_COLUMNS] = grouped[COUNT_COLUMNS].round(1)

    # Latency: convert ms -> s, then round to two decimals.
    grouped[LATENCY_COLUMNS] = (grouped[LATENCY_COLUMNS] / 1000.0).round(2)

    # Pooled latency distribution metrics already in seconds; keep two decimals.
    grouped[LATENCY_DISTRIBUTION_COLUMNS] = grouped[LATENCY_DISTRIBUTION_COLUMNS].round(2)

    # Rate metrics: convert to percentage strings with one decimal.
    for rate_col in RATE_COLUMNS:
        grouped[rate_col] = (grouped[rate_col] * 100.0).round(1).map(lambda v: f"{v:.1f}%")

    # Configure pandas display so no columns are hidden in console output.
    pd.set_option("display.max_columns", None)
    pd.set_option("display.width", 2000)
    pd.set_option("display.max_colwidth", None)

    # Persist the final formatted grouped results as CSV.
    grouped.to_csv(output_csv_file, index=False)

    markdown_table = _to_markdown_table(grouped)
    print(markdown_table)
    print(f"\nSaved aggregated CSV to: {output_csv_file}")


if __name__ == "__main__":
    main()
