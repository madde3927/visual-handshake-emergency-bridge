#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from openai import OpenAI
from openai import APIConnectionError, APIStatusError, APITimeoutError, InternalServerError, RateLimitError

# ---------------------------------------------------------------------------
# API configuration
# ---------------------------------------------------------------------------
OPENAI_MODEL = "gpt-5.4-mini-2026-03-17"
OPENAI_BASE_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
RETRYABLE_ERROR_WORDS = ("502", "503", "bad gateway", "service unavailable")
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_BASE_SECONDS = 1.5


@dataclass
class SummaryJob:
    run_id: str
    prompt_version: str
    jsonl_path: str


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Recover failed OpenAI 502/503 benchmark records from JSONL logs."
    )
    parser.add_argument(
        "--summary-csv",
        default="dataset/evaluation_results/summary.csv",
        help="Path to summary.csv (supports mixed old/new header formats).",
    )
    parser.add_argument(
        "--dataset-root",
        default="dataset",
        help="Local dataset root that maps container paths like /dataset/...",
    )
    parser.add_argument(
        "--output-jsonl",
        default="dataset/evaluation_results/recovered_responses.jsonl",
        help="Append-only output file for recovered records.",
    )
    parser.add_argument(
        "--transition-id",
        default=None,
        help="Optional override for transition_id passed into prompt builder.",
    )
    parser.add_argument(
        "--waypoint-context",
        default=None,
        help="Optional override for waypoint_context passed into prompt builder.",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=DEFAULT_MAX_RETRIES,
        help="Max retry attempts for OpenAI call per failed line.",
    )
    parser.add_argument(
        "--backoff-base-seconds",
        type=float,
        default=DEFAULT_BACKOFF_BASE_SECONDS,
        help="Exponential backoff base in seconds.",
    )
    parser.add_argument(
        "--limit-failures",
        type=int,
        default=0,
        help="Optional cap for number of failed lines to process (0 = no limit).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser.parse_args()


def import_prompt_builder(project_root: Path):
    middleware_dir = project_root / "middleware"
    if not middleware_dir.exists():
        raise FileNotFoundError(f"Missing middleware directory: {middleware_dir}")
    if str(middleware_dir) not in sys.path:
        sys.path.insert(0, str(middleware_dir))

    from passability_prompt import build_passability_prompt  # type: ignore
    return build_passability_prompt


@contextmanager
def prompt_version_env(prompt_version: str):
    previous = os.environ.get("PROMPT_VERSION")
    os.environ["PROMPT_VERSION"] = (prompt_version or "v1").strip() or "v1"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("PROMPT_VERSION", None)
        else:
            os.environ["PROMPT_VERSION"] = previous


def is_separator_line(line: str) -> bool:
    return bool(line.strip()) and set(line.strip()) == {"-"}


def parse_summary_jobs(summary_csv_path: Path) -> list[SummaryJob]:
    """
    Robust parser for summary.csv with mixed schemas and separator lines.
    Uses pandas section-wise as requested.
    """
    if not summary_csv_path.exists():
        raise FileNotFoundError(f"summary.csv not found: {summary_csv_path}")

    sections: list[tuple[str, list[str]]] = []
    active_header: str | None = None
    active_rows: list[str] = []

    with summary_csv_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n")
            stripped = line.strip()

            if not stripped:
                continue

            if stripped.startswith("timestamp_utc,") and "jsonl_path" in stripped:
                if active_header and active_rows:
                    sections.append((active_header, active_rows))
                active_header = stripped
                active_rows = []
                continue

            if active_header is None:
                continue

            if is_separator_line(stripped):
                continue

            if "," not in stripped:
                continue

            active_rows.append(stripped)

    if active_header and active_rows:
        sections.append((active_header, active_rows))

    jobs: list[SummaryJob] = []
    seen_jsonl_paths: set[str] = set()

    for header, rows in sections:
        blob = header + "\n" + "\n".join(rows) + "\n"
        df = pd.read_csv(
            StringIO(blob),
            dtype=str,
            engine="python",
            on_bad_lines="skip",
        )

        required_columns = {"run_id", "prompt_version", "jsonl_path"}
        if not required_columns.issubset(df.columns):
            logging.warning("Skipping malformed CSV section with columns: %s", list(df.columns))
            continue

        for _, row in df.iterrows():
            jsonl_path = str(row.get("jsonl_path", "")).strip()
            if not jsonl_path:
                continue
            if jsonl_path in seen_jsonl_paths:
                continue
            seen_jsonl_paths.add(jsonl_path)

            run_id = str(row.get("run_id", "")).strip()
            prompt_version = str(row.get("prompt_version", "")).strip() or "v1"
            jobs.append(SummaryJob(run_id=run_id, prompt_version=prompt_version, jsonl_path=jsonl_path))

    return jobs


def resolve_project_root(summary_csv_path: Path) -> Path:
    # summary expected under <project_root>/dataset/evaluation_results/summary.csv
    return summary_csv_path.resolve().parents[2]


def resolve_dataset_path(raw_path: str, project_root: Path, dataset_root: Path) -> Path:
    raw = (raw_path or "").strip()
    if not raw:
        return Path("")

    p = Path(raw)
    if p.is_absolute() and p.exists():
        return p

    normalized = raw.replace("\\", "/")

    if normalized.startswith("/dataset/"):
        relative = normalized[len("/dataset/") :]
        return dataset_root / relative

    if normalized.startswith("dataset/"):
        return project_root / normalized

    if normalized.startswith("/"):
        return project_root / normalized.lstrip("/")

    return project_root / normalized


def detect_mime_type(image_path: Path) -> str:
    ext = image_path.suffix.lower()
    if ext == ".png":
        return "image/png"
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    if ext == ".gif":
        return "image/gif"
    return "application/octet-stream"


def encode_image_base64(image_path: Path) -> tuple[str, str]:
    mime_type = detect_mime_type(image_path)
    data = image_path.read_bytes()
    return base64.b64encode(data).decode("ascii"), mime_type


def stringify_error_value(error_value: Any) -> str:
    if isinstance(error_value, str):
        return error_value
    try:
        return json.dumps(error_value, ensure_ascii=True)
    except Exception:
        return str(error_value)


def is_target_failure_record(record: dict[str, Any]) -> bool:
    raw_response = record.get("raw_response")
    if not isinstance(raw_response, dict):
        return False
    if "error" not in raw_response:
        return False

    error_value = raw_response.get("error")
    if error_value in (None, "", {}, []):
        return False

    error_text = stringify_error_value(error_value).lower()
    return any(word in error_text for word in RETRYABLE_ERROR_WORDS)


def extract_json_object(text: str) -> dict[str, Any] | None:
    candidates: list[str] = [text.strip()]

    block = re.search(r"\{[\s\S]*\}", text)
    if block:
        candidates.append(block.group(0).strip())

    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed

    return None


def parse_model_output_fields(parsed_json: dict[str, Any]) -> tuple[bool | None, bool | None, str | None, bool | None]:
    model_is_passable = parsed_json.get("is_passable")
    if not isinstance(model_is_passable, bool):
        predicted = parsed_json.get("predicted_passable")
        model_is_passable = predicted if isinstance(predicted, bool) else None

    model_is_transition_area = parsed_json.get("is_transition_area")
    if not isinstance(model_is_transition_area, bool):
        model_is_transition_area = None

    model_blocker_type = parsed_json.get("blocker_type")
    if not isinstance(model_blocker_type, str):
        model_blocker_type = None

    model_is_ai_generated = parsed_json.get("is_ai_generated")
    if not isinstance(model_is_ai_generated, bool):
        model_is_ai_generated = None

    return model_is_passable, model_is_transition_area, model_blocker_type, model_is_ai_generated


def is_retryable_openai_exception(exc: Exception) -> bool:
    if isinstance(exc, (APITimeoutError, APIConnectionError, InternalServerError, RateLimitError)):
        return True
    if isinstance(exc, APIStatusError):
        status = getattr(exc, "status_code", None)
        return status in RETRYABLE_STATUS_CODES
    return False


def completion_to_dict(completion: Any) -> dict[str, Any]:
    if hasattr(completion, "model_dump"):
        return completion.model_dump()
    if isinstance(completion, dict):
        return completion
    if hasattr(completion, "model_dump_json"):
        return json.loads(completion.model_dump_json())
    raise TypeError("Unsupported OpenAI completion object type")


def call_openai_chat_completion(
    client: OpenAI,
    prompt_text: str,
    image_b64: str,
    mime_type: str,
    max_retries: int,
    backoff_base_seconds: float,
) -> tuple[dict[str, Any], dict[str, Any], float]:
    last_exc: Exception | None = None

    for attempt in range(1, max_retries + 1):
        start = time.perf_counter()
        try:
            completion = client.chat.completions.create(
                model=OPENAI_MODEL,
                response_format={"type": "json_object"},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt_text},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{image_b64}",
                                },
                            },
                        ],
                    }
                ],
                timeout=240,
            )
            latency_ms = (time.perf_counter() - start) * 1000.0

            payload_dict = completion_to_dict(completion)

            content = ""
            if completion.choices:
                content_obj = completion.choices[0].message.content
                if isinstance(content_obj, str):
                    content = content_obj
                elif isinstance(content_obj, list):
                    parts = []
                    for part in content_obj:
                        if isinstance(part, dict):
                            maybe_text = part.get("text")
                            if isinstance(maybe_text, str):
                                parts.append(maybe_text)
                    content = "".join(parts)
                else:
                    content = str(content_obj)

            parsed_json = extract_json_object(content)
            if parsed_json is None:
                raise ValueError(f"Model output is not valid JSON object: {content[:300]}")

            return payload_dict, parsed_json, latency_ms

        except Exception as exc:
            last_exc = exc
            if attempt < max_retries and is_retryable_openai_exception(exc):
                sleep_s = backoff_base_seconds ** attempt
                logging.warning(
                    "Retryable OpenAI error (attempt %d/%d). Sleeping %.2fs. Error: %s",
                    attempt,
                    max_retries,
                    sleep_s,
                    exc,
                )
                time.sleep(sleep_s)
                continue
            raise

    if last_exc:
        raise last_exc
    raise RuntimeError("Unknown OpenAI call failure")


def iter_jsonl_records(jsonl_path: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    with jsonl_path.open("r", encoding="utf-8", errors="replace") as f:
        for line_number, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                logging.warning("Skipping malformed JSON at %s line %d", jsonl_path, line_number)
                continue
            if isinstance(record, dict):
                yield line_number, record


def main() -> int:
    args = parse_args()
    setup_logging(args.verbose)

    summary_csv_path = Path(args.summary_csv).resolve()
    project_root = resolve_project_root(summary_csv_path)
    dataset_root = Path(args.dataset_root)
    if not dataset_root.is_absolute():
        dataset_root = (project_root / dataset_root).resolve()

    output_jsonl = Path(args.output_jsonl)
    if not output_jsonl.is_absolute():
        output_jsonl = (project_root / output_jsonl).resolve()
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)

    build_passability_prompt = import_prompt_builder(project_root)

    jobs = parse_summary_jobs(summary_csv_path)
    if not jobs:
        logging.error("No jsonl jobs found in summary CSV.")
        return 1

    logging.info("Found %d JSONL files from summary.csv", len(jobs))
    logging.info("Output append file: %s", output_jsonl)

    # Base URL is provided as full endpoint; SDK expects root, so strip trailing path.
    sdk_base_url = OPENAI_BASE_URL
    if sdk_base_url.endswith("/chat/completions"):
        sdk_base_url = sdk_base_url[: -len("/chat/completions")]

    if not OPENAI_API_KEY:
        raise SystemExit(
            "OPENAI_API_KEY is required. Set it in a local ignored environment file or shell session."
        )

    client = OpenAI(
        api_key=OPENAI_API_KEY,
        base_url=sdk_base_url,
    )

    total_lines_scanned = 0
    total_failures_found = 0
    total_recovered = 0
    total_skipped = 0

    with output_jsonl.open("a", encoding="utf-8") as out_f:
        for job_index, job in enumerate(jobs, start=1):
            jsonl_path = resolve_dataset_path(job.jsonl_path, project_root, dataset_root)
            if not jsonl_path.exists():
                logging.warning(
                    "JSONL missing (%d/%d): %s -> resolved %s",
                    job_index,
                    len(jobs),
                    job.jsonl_path,
                    jsonl_path,
                )
                continue

            logging.info("Processing (%d/%d): %s", job_index, len(jobs), jsonl_path)

            for line_number, record in iter_jsonl_records(jsonl_path):
                total_lines_scanned += 1

                if not is_target_failure_record(record):
                    continue

                total_failures_found += 1
                if args.limit_failures > 0 and total_failures_found > args.limit_failures:
                    logging.info("Reached --limit-failures=%d; stopping.", args.limit_failures)
                    logging.info(
                        "Summary: scanned=%d failures_found=%d recovered=%d skipped=%d",
                        total_lines_scanned,
                        total_failures_found - 1,
                        total_recovered,
                        total_skipped,
                    )
                    return 0

                prompt_version = str(record.get("prompt_version") or job.prompt_version or "v1").strip()
                image_ref = str(record.get("image_ref", "")).strip()
                image_path = resolve_dataset_path(image_ref, project_root, dataset_root)

                if not image_ref or not image_path.exists():
                    total_skipped += 1
                    logging.error(
                        "Skip missing image at %s line %d. image_ref=%s resolved=%s",
                        jsonl_path,
                        line_number,
                        image_ref,
                        image_path,
                    )
                    continue

                try:
                    image_b64, mime_type = encode_image_base64(image_path)

                    with prompt_version_env(prompt_version):
                        prompt_text = build_passability_prompt(
                            image_ref=image_ref,
                            transition_id=args.transition_id,
                            waypoint_context=args.waypoint_context,
                        )

                    raw_success_payload, parsed_json, latency_ms = call_openai_chat_completion(
                        client=client,
                        prompt_text=prompt_text,
                        image_b64=image_b64,
                        mime_type=mime_type,
                        max_retries=args.max_retries,
                        backoff_base_seconds=args.backoff_base_seconds,
                    )

                    (
                        model_is_passable,
                        model_is_transition_area,
                        model_blocker_type,
                        model_is_ai_generated,
                    ) = parse_model_output_fields(parsed_json)

                    if model_is_passable is None:
                        raise ValueError(
                            f"Recovered JSON missing boolean is_passable/predicted_passable: {parsed_json}"
                        )

                    # Preserve original key order by copying original dict and replacing values.
                    updated_record = dict(record)
                    updated_record["timestamp_utc"] = utc_now_iso()
                    updated_record["model_is_ai_generated"] = model_is_ai_generated
                    updated_record["model_is_passable"] = model_is_passable
                    updated_record["model_is_transition_area"] = model_is_transition_area
                    updated_record["model_blocker_type"] = model_blocker_type

                    # Recalculate only for new schema where latency_ms exists.
                    if "latency_ms" in updated_record:
                        updated_record["latency_ms"] = round(latency_ms, 3)

                    # Replace raw_response with full successful payload from OpenAI SDK.
                    updated_record["raw_response"] = raw_success_payload

                    out_f.write(json.dumps(updated_record, ensure_ascii=True) + "\n")
                    out_f.flush()

                    total_recovered += 1
                    logging.info(
                        "Recovered: %s line %d | run_id=%s | image=%s",
                        jsonl_path.name,
                        line_number,
                        updated_record.get("run_id"),
                        image_ref,
                    )

                except Exception as exc:
                    total_skipped += 1
                    logging.exception(
                        "Recovery failed at %s line %d | run_id=%s | image=%s | error=%s",
                        jsonl_path,
                        line_number,
                        record.get("run_id"),
                        image_ref,
                        exc,
                    )

                if (total_failures_found % 25) == 0:
                    logging.info(
                        "Progress: scanned=%d failures_found=%d recovered=%d skipped=%d",
                        total_lines_scanned,
                        total_failures_found,
                        total_recovered,
                        total_skipped,
                    )

    logging.info("Done.")
    logging.info(
        "Summary: scanned=%d failures_found=%d recovered=%d skipped=%d output=%s",
        total_lines_scanned,
        total_failures_found,
        total_recovered,
        total_skipped,
        output_jsonl,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
