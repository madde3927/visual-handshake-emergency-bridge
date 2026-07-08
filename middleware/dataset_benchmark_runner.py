import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_cli_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Middleware dataset evaluation runner")
    parser.add_argument("--api-url", default="http://localhost:8080", help="Middleware API base URL")
    parser.add_argument("--dataset-dir", default="/dataset", help="Dataset root path")
    parser.add_argument("--annotations", default="/dataset/annotations.json", help="Annotations JSON path")
    parser.add_argument("--images-dir", default="/dataset/images", help="Images directory")
    parser.add_argument("--output-dir", default="/dataset/evaluation_results", help="Evaluation output directory")
    parser.add_argument("--run-id", default="", help="Run identifier")
    parser.add_argument("--waypoint-context", default="eval_runner", help="Waypoint context tag")
    parser.add_argument("--transition-id", default="eval_transition", help="Transition id tag for evaluation")
    parser.add_argument("--pause-file", default="", help="Pause when this file exists")
    parser.add_argument(
        "--pause-poll-seconds",
        type=float,
        default=2.0,
        help="Pause check interval in seconds",
    )
    return parser.parse_args()


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_env_snapshot() -> dict:
    env_path = Path("/app/.env")
    snapshot = {
        "VLM_PROVIDER": os.getenv("VLM_PROVIDER"),
        "OLLAMA_MODEL": os.getenv("OLLAMA_MODEL"),
        "PROMPT_VERSION": os.getenv("PROMPT_VERSION"),
        "OPENAI_MODEL": os.getenv("OPENAI_MODEL"),
        "RUNPOD_MODEL": os.getenv("RUNPOD_MODEL"),
    }

    if env_path.exists():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in snapshot and not snapshot.get(key):
                snapshot[key] = value.strip()

    return snapshot


def normalize_provider_mode(value: str | None) -> str | None:
    if not value:
        return None
    lowered = value.strip().lower()
    if lowered == "local":
        return "local_ollama"
    if lowered == "remote":
        return "remote_openai"
    return lowered


def build_config_snapshot(env_snapshot: dict, provider_mode: str | None) -> dict:
    resolved_provider = normalize_provider_mode(provider_mode or env_snapshot.get("VLM_PROVIDER")) or ""
    config_snapshot = {
        "VLM_PROVIDER": resolved_provider or env_snapshot.get("VLM_PROVIDER"),
        "PROMPT_VERSION": env_snapshot.get("PROMPT_VERSION"),
    }

    if resolved_provider == "local_ollama":
        config_snapshot["OLLAMA_MODEL"] = env_snapshot.get("OLLAMA_MODEL")
    elif resolved_provider == "remote_openai":
        config_snapshot["OPENAI_MODEL"] = env_snapshot.get("OPENAI_MODEL")
    elif resolved_provider == "remote_runpod":
        config_snapshot["RUNPOD_MODEL"] = env_snapshot.get("RUNPOD_MODEL")

    return config_snapshot


def normalize_run_id_for_files(run_id: str) -> str:
    trimmed = run_id.strip()
    if trimmed.startswith("dataset_"):
        return trimmed[len("dataset_") :]
    return trimmed


def get_health(api_url: str) -> dict:
    response = requests.get(f"{api_url.rstrip('/')}/health", timeout=20)
    response.raise_for_status()
    return response.json()


def verify_transition(api_url: str, image_ref: str, transition_id: str, waypoint_context: str) -> dict:
    payload = {
        "image_ref": image_ref,
        "transition_id": transition_id,
        "waypoint_context": waypoint_context,
    }
    for attempt in range(3):
        response = requests.post(f"{api_url.rstrip('/')}/verify-transition", json=payload, timeout=240)
        if response.status_code == 503 and attempt < 2:
            time.sleep(3)
            continue
        response.raise_for_status()
        return response.json()

    response.raise_for_status()
    return response.json()


def init_metric_bucket() -> dict:
    return {
        "samples": 0,
        "tp": 0,
        "fp": 0,
        "tn": 0,
        "fn": 0,
        "latency_ms_total": 0.0,
        "latency_ms_count": 0,
    }


def update_metrics(bucket: dict, predicted: bool, expected: bool, latency_ms: float | None) -> None:
    bucket["samples"] += 1
    if predicted and expected:
        bucket["tp"] += 1
    elif predicted and not expected:
        bucket["fp"] += 1
    elif (not predicted) and (not expected):
        bucket["tn"] += 1
    else:
        bucket["fn"] += 1

    if latency_ms is not None:
        bucket["latency_ms_total"] += latency_ms
        bucket["latency_ms_count"] += 1


def finalize_metrics(bucket: dict) -> dict:
    samples = bucket["samples"]
    accuracy = (bucket["tp"] + bucket["tn"]) / samples if samples else 0.0
    fp = bucket["fp"]
    tn = bucket["tn"]
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    latency_count = bucket["latency_ms_count"]
    latency_avg = (
        bucket["latency_ms_total"] / latency_count if latency_count else 0.0
    )
    return {
        "samples": samples,
        "tp": bucket["tp"],
        "fp": bucket["fp"],
        "tn": bucket["tn"],
        "fn": bucket["fn"],
        "accuracy": accuracy,
        "fpr": fpr,
        "latency_ms_avg": latency_avg,
    }


def wait_for_pause(pause_file: str, poll_seconds: float) -> None:
    if not pause_file:
        return

    path = Path(pause_file)
    notified = False
    while path.exists():
        if not notified:
            print(f"[pause] Paused. Remove {path} to continue.", flush=True)
            notified = True
        if sys.stdin.isatty():
            try:
                input("Press Enter to continue (will clear pause file if possible)... ")
                try:
                    path.unlink()
                except OSError:
                    pass
            except EOFError:
                pass
        time.sleep(max(poll_seconds, 0.2))


def main() -> int:
    args = parse_cli_args()

    annotations_path = Path(args.annotations)
    images_dir = Path(args.images_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    benchmark_run_id = args.run_id.strip()
    evaluation_context = args.waypoint_context.strip() or "eval_runner"
    evaluation_transition_id = args.transition_id.strip() or "eval_transition"

    if not benchmark_run_id:
        benchmark_run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    else:
        benchmark_run_id = benchmark_run_id

    annotations = load_json(annotations_path)
    health = get_health(args.api_url)
    env_snapshot = load_env_snapshot()

    file_run_id = normalize_run_id_for_files(benchmark_run_id)
    jsonl_path = output_dir / f"dataset_all_{file_run_id}.jsonl"
    summary_csv_path = output_dir / "summary.csv"
    manifest_path = output_dir / f"run_manifest_dataset_{file_run_id}.json"

    overall_metrics = init_metric_bucket()
    door_metrics = init_metric_bucket()
    doorless_metrics = init_metric_bucket()
    observed_prompt_version: str | None = None

    with jsonl_path.open("w", encoding="utf-8") as jsonl_file:
        for filename, annotation in annotations.items():
            wait_for_pause(args.pause_file, args.pause_poll_seconds)
            image_path = images_dir / filename
            image_ref = str(image_path)

            label_is_ai_generated = bool(annotation.get("is_ai_generated", False))
            label_is_passable = bool(annotation.get("is_passable", False))
            label_is_transition_area = bool(annotation.get("is_transition_area", False))
            label_blocker_type = annotation.get("blocker_type", "None")

            expected_passable = label_is_passable
            start_ts = time.time()
            verify_response = verify_transition(
                args.api_url,
                image_ref=image_ref,
                transition_id=evaluation_transition_id,
                waypoint_context=evaluation_context,
            )
            latency_ms = (time.time() - start_ts) * 1000.0

            if observed_prompt_version is None:
                candidate = verify_response.get("prompt_version")
                if isinstance(candidate, str) and candidate.strip():
                    observed_prompt_version = candidate.strip()

            predicted_passable = bool(verify_response.get("predicted_passable", False))
            update_metrics(overall_metrics, predicted_passable, expected_passable, latency_ms)
            if label_blocker_type == "Door":
                update_metrics(door_metrics, predicted_passable, expected_passable, latency_ms)
            elif label_blocker_type in {"None", "Obstacle"}:
                update_metrics(doorless_metrics, predicted_passable, expected_passable, latency_ms)

            record = {
                "timestamp_utc": utc_now_iso(),
                "run_id": benchmark_run_id,
                "image_ref": image_ref,
                "dataset_annotations": str(annotations_path),
                "provider": verify_response.get("provider"),
                "provider_model": verify_response.get("provider_model"),
                "prompt_version": verify_response.get("prompt_version"),
                "label_is_ai_generated": label_is_ai_generated,
                "label_is_passable": label_is_passable,
                "label_is_transition_area": label_is_transition_area,
                "label_blocker_type": label_blocker_type,
                "model_is_ai_generated": verify_response.get("model_is_ai_generated"),
                "model_is_passable": verify_response.get("model_is_passable"),
                "model_is_transition_area": verify_response.get("model_is_transition_area"),
                "model_blocker_type": verify_response.get("model_blocker_type"),
                "latency_ms": round(latency_ms, 3),
                "raw_response": verify_response.get("raw_response"),
            }
            line = json.dumps(record, ensure_ascii=True) + "\n"
            jsonl_file.write(line)

    overall_summary = finalize_metrics(overall_metrics)
    door_summary = finalize_metrics(door_metrics)
    doorless_summary = finalize_metrics(doorless_metrics)

    provider_mode = normalize_provider_mode(health.get("provider_mode")) or health.get("provider_mode")
    config_snapshot = build_config_snapshot(env_snapshot, provider_mode)
    if not config_snapshot.get("PROMPT_VERSION") and observed_prompt_version:
        config_snapshot["PROMPT_VERSION"] = observed_prompt_version

    provider_model = None
    if provider_mode == "local_ollama":
        provider_model = config_snapshot.get("OLLAMA_MODEL")
    elif provider_mode == "remote_openai":
        provider_model = config_snapshot.get("OPENAI_MODEL")
    elif provider_mode == "remote_runpod":
        provider_model = config_snapshot.get("RUNPOD_MODEL")

    summary_row = {
        "timestamp_utc": utc_now_iso(),
        "run_id": benchmark_run_id,
        "provider_mode": config_snapshot.get("VLM_PROVIDER") or provider_mode,
        "provider_model": provider_model,
        "prompt_version": config_snapshot.get("PROMPT_VERSION"),
        "overall_samples": overall_summary["samples"],
        "overall_tp": overall_summary["tp"],
        "overall_fp": overall_summary["fp"],
        "overall_tn": overall_summary["tn"],
        "overall_fn": overall_summary["fn"],
        "overall_accuracy": f"{overall_summary['accuracy']:.6f}",
        "overall_fpr": f"{overall_summary['fpr']:.6f}",
        "overall_latency_ms_avg": f"{overall_summary['latency_ms_avg']:.3f}",
        "door_samples": door_summary["samples"],
        "door_tp": door_summary["tp"],
        "door_fp": door_summary["fp"],
        "door_tn": door_summary["tn"],
        "door_fn": door_summary["fn"],
        "door_accuracy": f"{door_summary['accuracy']:.6f}",
        "door_fpr": f"{door_summary['fpr']:.6f}",
        "door_latency_ms_avg": f"{door_summary['latency_ms_avg']:.3f}",
        "doorless_samples": doorless_summary["samples"],
        "doorless_tp": doorless_summary["tp"],
        "doorless_fp": doorless_summary["fp"],
        "doorless_tn": doorless_summary["tn"],
        "doorless_fn": doorless_summary["fn"],
        "doorless_accuracy": f"{doorless_summary['accuracy']:.6f}",
        "doorless_fpr": f"{doorless_summary['fpr']:.6f}",
        "doorless_latency_ms_avg": f"{doorless_summary['latency_ms_avg']:.3f}",
        "jsonl_path": str(jsonl_path),
        "manifest_path": str(manifest_path),
    }

    manifest = {
        "timestamp_utc": utc_now_iso(),
        "run_id": benchmark_run_id,
        "api_url": args.api_url,
        "config_snapshot": config_snapshot,
        "dataset": {
            "dataset_dir": args.dataset_dir,
            "annotations": str(annotations_path),
            "images_dir": str(images_dir),
            "samples": overall_summary["samples"],
        },
        "outputs": {
            "jsonl_path": str(jsonl_path),
            "manifest_path": str(manifest_path),
            "summary_csv_path": str(summary_csv_path),
        },
        "metrics": {
            "overall": overall_summary,
            "door": door_summary,
            "doorless": doorless_summary,
        },
    }

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=True, indent=2), encoding="utf-8")

    write_header = not summary_csv_path.exists()
    with summary_csv_path.open("a", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(summary_row.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(summary_row)

    print(json.dumps(summary_row, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())