#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Any

import pandas as pd


# Old-schema rows do not carry explicit latency_ms, so latency is derived from
# timestamp deltas. Patched/retried records can introduce large discontinuities
# (e.g., days later), which are not per-sample latency and must be clamped.
DEFAULT_MAX_OLD_GAP_MS = 300_000.0


@dataclass
class RunSource:
    jsonl_path_raw: str
    manifest_path_raw: str
    jsonl_path_resolved: Path


@dataclass
class MetricBucket:
    samples: int = 0
    tp: int = 0
    fp: int = 0
    tn: int = 0
    fn: int = 0
    latency_sum_ms: float = 0.0
    latency_count: int = 0

    def add_classification(self, label_passable: bool, model_passable: bool) -> None:
        self.samples += 1
        if label_passable and model_passable:
            self.tp += 1
        elif (not label_passable) and model_passable:
            self.fp += 1
        elif (not label_passable) and (not model_passable):
            self.tn += 1
        else:
            self.fn += 1

    def add_latency(self, latency_ms: float) -> None:
        self.latency_sum_ms += latency_ms
        self.latency_count += 1

    def finalize(self) -> dict[str, Any]:
        accuracy = (self.tp + self.tn) / self.samples if self.samples else 0.0
        fpr = self.fp / (self.fp + self.tn) if (self.fp + self.tn) else 0.0
        latency_avg = self.latency_sum_ms / self.latency_count if self.latency_count else 0.0
        return {
            "samples": self.samples,
            "tp": self.tp,
            "fp": self.fp,
            "tn": self.tn,
            "fn": self.fn,
            "accuracy": accuracy,
            "fpr": fpr,
            "latency_ms_avg": latency_avg,
        }


@dataclass
class PendingOldLatency:
    timestamp: datetime
    subgroup: str | None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Master Recalculator: rebuild unified summary CSV from raw JSONL logs"
    )
    parser.add_argument(
        "--summary-csv",
        default="dataset/evaluation_results/summary.csv",
        help="Existing summary CSV used for jsonl/manifest path discovery.",
    )
    parser.add_argument(
        "--jsonl-dir",
        default="dataset/evaluation_results",
        help="Directory to scan for .jsonl files when needed.",
    )
    parser.add_argument(
        "--scan-missing",
        action="store_true",
        help="Also scan jsonl-dir and include runs not listed in summary-csv.",
    )
    parser.add_argument(
        "--annotations",
        default="dataset/annotations.json",
        help="Annotations JSON path used as primary label source when image entry exists.",
    )
    parser.add_argument(
        "--max-old-gap-ms",
        type=float,
        default=DEFAULT_MAX_OLD_GAP_MS,
        help="Max accepted old-schema timestamp delta in ms before fallback to running mean.",
    )
    parser.add_argument(
        "--output-csv",
        default="dataset/evaluation_results/recalculated_summary.csv",
        help="Path for newly recalculated summary CSV.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging.",
    )
    return parser.parse_args()


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(asctime)s | %(levelname)s | %(message)s")


def is_section_separator(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if stripped.startswith("-") and stripped.endswith("-"):
        return True
    return False


def normalize_provider_mode(provider: str | None) -> str:
    if not provider:
        return ""
    value = provider.strip().lower()
    if value == "remote":
        return "remote_openai"
    if value == "local":
        return "local_ollama"
    return value


def parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "y"}:
            return True
        if lowered in {"false", "0", "no", "n", "", "null", "none"}:
            return False
    return None


def parse_iso8601(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def resolve_repo_root(base_file: Path) -> Path:
    # Expected defaults point inside <repo>/dataset/evaluation_results.
    return base_file.resolve().parents[2]


def resolve_dataset_path(raw_path: str, repo_root: Path) -> Path:
    raw = (raw_path or "").strip()
    if not raw:
        return Path("")

    candidate = Path(raw)
    if candidate.is_absolute() and candidate.exists():
        return candidate

    normalized = raw.replace("\\", "/")
    if normalized.startswith("/dataset/"):
        return repo_root / "dataset" / normalized[len("/dataset/") :]
    if normalized.startswith("dataset/"):
        return repo_root / normalized
    if normalized.startswith("/"):
        return repo_root / normalized.lstrip("/")
    return repo_root / normalized


def normalize_jsonl_raw_path(path: Path, repo_root: Path) -> str:
    relative = path.resolve().relative_to((repo_root / "dataset").resolve())
    return f"/dataset/{str(relative).replace('\\', '/')}"


def default_manifest_from_jsonl_raw(jsonl_raw: str) -> str:
    filename = Path(jsonl_raw).name
    stem = filename[:-6] if filename.lower().endswith(".jsonl") else filename
    suffix = stem[len("dataset_all_") :] if stem.startswith("dataset_all_") else stem
    return f"/dataset/evaluation_results/run_manifest_dataset_{suffix}.json"


def parse_summary_sources(summary_csv: Path, repo_root: Path) -> list[RunSource]:
    if not summary_csv.exists():
        logging.warning("Summary CSV not found, skipping summary-based discovery: %s", summary_csv)
        return []

    sections: list[tuple[str, list[str]]] = []
    active_header: str | None = None
    active_rows: list[str] = []

    with summary_csv.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            stripped = line.strip()

            if not stripped:
                continue

            if stripped.startswith("timestamp_utc,") and "jsonl_path" in stripped and "manifest_path" in stripped:
                if active_header and active_rows:
                    sections.append((active_header, active_rows))
                active_header = stripped
                active_rows = []
                continue

            if active_header is None:
                continue

            if is_section_separator(stripped):
                continue

            if "," not in stripped:
                continue

            active_rows.append(stripped)

    if active_header and active_rows:
        sections.append((active_header, active_rows))

    sources: list[RunSource] = []
    seen_raw_paths: set[str] = set()

    for header, rows in sections:
        csv_blob = header + "\n" + "\n".join(rows) + "\n"
        df = pd.read_csv(StringIO(csv_blob), dtype=str, engine="python", on_bad_lines="skip")

        required_columns = {"jsonl_path", "manifest_path"}
        if not required_columns.issubset(df.columns):
            logging.warning("Skipping malformed summary section, columns=%s", list(df.columns))
            continue

        for _, row in df.iterrows():
            jsonl_path_raw = str(row.get("jsonl_path", "")).strip()
            manifest_path_raw = str(row.get("manifest_path", "")).strip()

            if not jsonl_path_raw or jsonl_path_raw.lower() in {"none", "nan"}:
                continue
            if not jsonl_path_raw.lower().endswith(".jsonl"):
                continue
            if jsonl_path_raw in seen_raw_paths:
                continue

            jsonl_resolved = resolve_dataset_path(jsonl_path_raw, repo_root)
            sources.append(
                RunSource(
                    jsonl_path_raw=jsonl_path_raw,
                    manifest_path_raw=manifest_path_raw,
                    jsonl_path_resolved=jsonl_resolved,
                )
            )
            seen_raw_paths.add(jsonl_path_raw)

    return sources


def scan_jsonl_sources(jsonl_dir: Path, repo_root: Path, existing_raw_paths: set[str]) -> list[RunSource]:
    if not jsonl_dir.exists():
        return []

    scanned: list[RunSource] = []
    for path in sorted(jsonl_dir.glob("*.jsonl")):
        jsonl_raw = normalize_jsonl_raw_path(path, repo_root)
        if jsonl_raw in existing_raw_paths:
            continue
        scanned.append(
            RunSource(
                jsonl_path_raw=jsonl_raw,
                manifest_path_raw=default_manifest_from_jsonl_raw(jsonl_raw),
                jsonl_path_resolved=path.resolve(),
            )
        )
    return scanned


def get_subgroup(label_blocker_type: str | None) -> str | None:
    if not isinstance(label_blocker_type, str):
        return None
    value = label_blocker_type.strip()
    if value == "Door":
        return "door"
    if value in {"None", "Obstacle"}:
        return "doorless"
    return None


def add_latency_to_buckets(buckets: dict[str, MetricBucket], subgroup: str | None, latency_ms: float) -> None:
    buckets["overall"].add_latency(latency_ms)
    if subgroup in {"door", "doorless"}:
        buckets[subgroup].add_latency(latency_ms)


def add_classification_to_buckets(
    buckets: dict[str, MetricBucket], subgroup: str | None, label_passable: bool, model_passable: bool
) -> None:
    buckets["overall"].add_classification(label_passable, model_passable)
    if subgroup in {"door", "doorless"}:
        buckets[subgroup].add_classification(label_passable, model_passable)


def choose_annotation_or_record(
    annotation: dict[str, Any], annotation_key: str, record: dict[str, Any], record_key: str
) -> Any:
    if annotation_key in annotation:
        return annotation.get(annotation_key)
    return record.get(record_key)


def bounded_old_latency(delta_ms: float, valid_old_latencies: list[float], max_old_gap_ms: float) -> float:
    if 0.0 <= delta_ms <= max_old_gap_ms:
        return delta_ms
    if valid_old_latencies:
        return sum(valid_old_latencies) / len(valid_old_latencies)
    return 0.0


def load_annotations(annotations_path: Path) -> dict[str, dict[str, Any]]:
    if not annotations_path.exists():
        logging.warning("Annotations file not found: %s", annotations_path)
        return {}

    with annotations_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict):
        logging.warning("Annotations payload is not a dictionary: %s", annotations_path)
        return {}

    clean: dict[str, dict[str, Any]] = {}
    for key, value in payload.items():
        if isinstance(key, str) and isinstance(value, dict):
            clean[key] = value
    return clean


def recalculate_for_jsonl(
    source: RunSource,
    annotations: dict[str, dict[str, Any]],
    max_old_gap_ms: float,
) -> dict[str, Any] | None:
    jsonl_path = source.jsonl_path_resolved
    if not jsonl_path.exists():
        logging.warning("JSONL missing, skipping: %s", jsonl_path)
        return None

    buckets = {
        "overall": MetricBucket(),
        "door": MetricBucket(),
        "doorless": MetricBucket(),
    }

    first_timestamp: str | None = None
    run_id: str | None = None
    provider_mode: str | None = None
    provider_model: str | None = None
    prompt_version: str | None = None

    pending_old: PendingOldLatency | None = None
    old_latency_values: list[float] = []

    lines_processed = 0
    unknown_blocker_rows = 0

    with jsonl_path.open("r", encoding="utf-8", errors="replace") as f:
        for line_number, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line:
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                logging.warning("Malformed JSON skipped: %s line %d", jsonl_path.name, line_number)
                continue

            if not isinstance(record, dict):
                continue

            lines_processed += 1

            if first_timestamp is None:
                first_timestamp = str(record.get("timestamp_utc", ""))
            if run_id is None:
                run_id = str(record.get("run_id", "")).strip() or jsonl_path.stem
            if provider_mode is None:
                provider_mode = normalize_provider_mode(str(record.get("provider", "")).strip())
            if provider_model is None:
                provider_model = str(record.get("provider_model", "")).strip()
            if prompt_version is None:
                prompt_version = str(record.get("prompt_version", "")).strip()

            image_ref = str(record.get("image_ref", "")).strip()
            image_name = Path(image_ref).name if image_ref else ""
            annotation = annotations.get(image_name, {})

            label_passable = parse_bool(
                choose_annotation_or_record(annotation, "is_passable", record, "label_is_passable")
            )
            if label_passable is None:
                label_passable = False

            blocker_type = choose_annotation_or_record(annotation, "blocker_type", record, "label_blocker_type")
            if not isinstance(blocker_type, str) or not blocker_type.strip():
                blocker_type = ""

            subgroup = get_subgroup(blocker_type)
            if subgroup is None:
                unknown_blocker_rows += 1

            model_passable = parse_bool(record.get("model_is_passable"))
            if model_passable is None:
                model_passable = False

            add_classification_to_buckets(buckets, subgroup, label_passable, model_passable)

            current_ts = parse_iso8601(record.get("timestamp_utc"))
            has_latency_key = "latency_ms" in record

            if has_latency_key:
                raw_latency = record.get("latency_ms")
                try:
                    latency_ms = float(raw_latency)
                except (TypeError, ValueError):
                    latency_ms = None
                if latency_ms is not None:
                    add_latency_to_buckets(buckets, subgroup, latency_ms)

                # If a pending old-schema row exists, close it using this line's timestamp.
                if pending_old is not None and current_ts is not None:
                    delta_ms = max(0.0, (current_ts - pending_old.timestamp).total_seconds() * 1000.0)
                    normalized_ms = bounded_old_latency(delta_ms, old_latency_values, max_old_gap_ms)
                    add_latency_to_buckets(buckets, pending_old.subgroup, normalized_ms)
                    old_latency_values.append(normalized_ms)
                    pending_old = None

                continue

            # Old schema latency fallback: assign delta to the previous old-schema row.
            if current_ts is not None:
                if pending_old is not None:
                    delta_ms = max(0.0, (current_ts - pending_old.timestamp).total_seconds() * 1000.0)
                    normalized_ms = bounded_old_latency(delta_ms, old_latency_values, max_old_gap_ms)
                    add_latency_to_buckets(buckets, pending_old.subgroup, normalized_ms)
                    old_latency_values.append(normalized_ms)
                pending_old = PendingOldLatency(timestamp=current_ts, subgroup=subgroup)

    # Old schema edge case: final row has no subsequent timestamp to form a delta.
    if pending_old is not None:
        if old_latency_values:
            final_latency_ms = sum(old_latency_values) / len(old_latency_values)
        else:
            final_latency_ms = 0.0
        add_latency_to_buckets(buckets, pending_old.subgroup, final_latency_ms)

    if lines_processed == 0:
        logging.warning("No valid rows in JSONL: %s", jsonl_path)
        return None

    overall = buckets["overall"].finalize()
    door = buckets["door"].finalize()
    doorless = buckets["doorless"].finalize()

    if unknown_blocker_rows:
        logging.warning(
            "%s had %d rows with unknown blocker type (included in overall only)",
            jsonl_path.name,
            unknown_blocker_rows,
        )

    return {
        "timestamp_utc": first_timestamp or "",
        "run_id": run_id or jsonl_path.stem,
        "provider_mode": provider_mode or "",
        "provider_model": provider_model or "",
        "prompt_version": prompt_version or "",
        "overall_samples": overall["samples"],
        "overall_tp": overall["tp"],
        "overall_fp": overall["fp"],
        "overall_tn": overall["tn"],
        "overall_fn": overall["fn"],
        "overall_accuracy": f"{overall['accuracy']:.6f}",
        "overall_fpr": f"{overall['fpr']:.6f}",
        "overall_latency_ms_avg": f"{overall['latency_ms_avg']:.3f}",
        "door_samples": door["samples"],
        "door_tp": door["tp"],
        "door_fp": door["fp"],
        "door_tn": door["tn"],
        "door_fn": door["fn"],
        "door_accuracy": f"{door['accuracy']:.6f}",
        "door_fpr": f"{door['fpr']:.6f}",
        "door_latency_ms_avg": f"{door['latency_ms_avg']:.3f}",
        "doorless_samples": doorless["samples"],
        "doorless_tp": doorless["tp"],
        "doorless_fp": doorless["fp"],
        "doorless_tn": doorless["tn"],
        "doorless_fn": doorless["fn"],
        "doorless_accuracy": f"{doorless['accuracy']:.6f}",
        "doorless_fpr": f"{doorless['fpr']:.6f}",
        "doorless_latency_ms_avg": f"{doorless['latency_ms_avg']:.3f}",
        "jsonl_path": source.jsonl_path_raw,
        "manifest_path": source.manifest_path_raw,
    }


def build_sources(summary_csv: Path, jsonl_dir: Path, repo_root: Path, scan_missing: bool) -> list[RunSource]:
    summary_sources = parse_summary_sources(summary_csv, repo_root)
    combined = list(summary_sources)

    if scan_missing:
        existing = {source.jsonl_path_raw for source in summary_sources}
        scanned = scan_jsonl_sources(jsonl_dir, repo_root, existing)
        combined.extend(scanned)
        logging.info("Added %d JSONL files from directory scan", len(scanned))

    # De-duplicate by raw path, preserving first seen ordering.
    deduped: list[RunSource] = []
    seen: set[str] = set()
    for source in combined:
        if source.jsonl_path_raw in seen:
            continue
        deduped.append(source)
        seen.add(source.jsonl_path_raw)

    return deduped


def main() -> int:
    args = parse_args()
    setup_logging(args.verbose)

    summary_csv = Path(args.summary_csv).resolve()
    repo_root = resolve_repo_root(summary_csv)

    jsonl_dir = Path(args.jsonl_dir)
    if not jsonl_dir.is_absolute():
        jsonl_dir = (repo_root / jsonl_dir).resolve()

    annotations_path = Path(args.annotations)
    if not annotations_path.is_absolute():
        annotations_path = (repo_root / annotations_path).resolve()

    output_csv = Path(args.output_csv)
    if not output_csv.is_absolute():
        output_csv = (repo_root / output_csv).resolve()
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    annotations = load_annotations(annotations_path)
    logging.info("Loaded %d annotation entries", len(annotations))

    sources = build_sources(summary_csv, jsonl_dir, repo_root, args.scan_missing)
    if not sources:
        logging.error("No JSONL sources discovered. Nothing to recalculate.")
        return 1

    logging.info("Discovered %d JSONL files to process", len(sources))

    rows: list[dict[str, Any]] = []
    for index, source in enumerate(sources, start=1):
        logging.info("[%d/%d] Recalculating %s", index, len(sources), source.jsonl_path_resolved.name)
        row = recalculate_for_jsonl(source, annotations, args.max_old_gap_ms)
        if row is None:
            continue
        rows.append(row)

    if not rows:
        logging.error("No recalculated rows were produced.")
        return 1

    columns = [
        "timestamp_utc",
        "run_id",
        "provider_mode",
        "provider_model",
        "prompt_version",
        "overall_samples",
        "overall_tp",
        "overall_fp",
        "overall_tn",
        "overall_fn",
        "overall_accuracy",
        "overall_fpr",
        "overall_latency_ms_avg",
        "door_samples",
        "door_tp",
        "door_fp",
        "door_tn",
        "door_fn",
        "door_accuracy",
        "door_fpr",
        "door_latency_ms_avg",
        "doorless_samples",
        "doorless_tp",
        "doorless_fp",
        "doorless_tn",
        "doorless_fn",
        "doorless_accuracy",
        "doorless_fpr",
        "doorless_latency_ms_avg",
        "jsonl_path",
        "manifest_path",
    ]

    out_df = pd.DataFrame(rows)
    out_df = out_df[columns]
    out_df.to_csv(output_csv, index=False)

    logging.info("Recalculation complete. Wrote %d rows to %s", len(out_df), output_csv)
    print(f"Done. Recalculated summary saved to: {output_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
