from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Optional

import json
import numpy as np
import pandas as pd


def find_repo_root(start: Optional[Path] = None) -> Path:
    current = (start or Path.cwd()).resolve()
    while current != current.parent:
        if (current / "dataset").exists():
            return current
        current = current.parent
    raise FileNotFoundError("Could not locate repo root containing dataset/")


def _normalize_bool(value) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if np.isnan(value):
            return None
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "false"}:
            return lowered == "true"
    return None


def resolve_container_path(path_str: Optional[str], repo_root: Path) -> Optional[Path]:
    if not path_str:
        return None
    raw = str(path_str)
    if raw.startswith("/dataset/"):
        parts = PurePosixPath(raw).parts[1:]
        return repo_root.joinpath(*parts)
    return Path(raw)


def resolve_image_path(image_ref: Optional[str], repo_root: Path) -> Optional[Path]:
    path = resolve_container_path(image_ref, repo_root)
    return path


def build_image_uri(image_path: Optional[Path]) -> Optional[str]:
    if not image_path:
        return None
    try:
        return image_path.resolve().as_uri()
    except OSError:
        return None


def list_eval_runs(repo_root: Path) -> pd.DataFrame:
    eval_dir = repo_root / "dataset" / "evaluation_results"
    summary_path = eval_dir / "summary.csv"

    if summary_path.exists():
        summary = pd.read_csv(summary_path)
        if "jsonl_path" in summary.columns:
            summary["jsonl_path"] = summary["jsonl_path"].apply(
                lambda p: resolve_container_path(p, repo_root)
            )
        if "manifest_path" in summary.columns:
            summary["manifest_path"] = summary["manifest_path"].apply(
                lambda p: resolve_container_path(p, repo_root)
            )
        return summary

    rows = []
    for jsonl_path in eval_dir.glob("*.jsonl"):
        run_id = _run_id_from_filename(jsonl_path.name)
        rows.append(
            {
                "run_id": run_id,
                "jsonl_path": jsonl_path,
                "manifest_path": None,
            }
        )
    return pd.DataFrame(rows)


def _run_id_from_filename(filename: str) -> str:
    name = filename
    if name.endswith(".jsonl"):
        name = name[: -len(".jsonl")]
    if name.startswith("dataset_all_"):
        return name.replace("dataset_all_", "", 1)
    if name.startswith("live_all_"):
        return name.replace("live_all_", "", 1)
    return name


def _find_jsonl_path(run_id: str, repo_root: Path) -> Optional[Path]:
    eval_dir = repo_root / "dataset" / "evaluation_results"
    candidates = list(eval_dir.glob(f"*{run_id}*.jsonl"))
    if not candidates and run_id.startswith("dataset_"):
        stripped = run_id.replace("dataset_", "", 1)
        candidates = list(eval_dir.glob(f"*{stripped}*.jsonl"))
    if candidates:
        return candidates[0]
    return None


def _find_manifest_path(run_id: str, repo_root: Path) -> Optional[Path]:
    eval_dir = repo_root / "dataset" / "evaluation_results"
    candidates = list(eval_dir.glob(f"*{run_id}*.json"))
    if not candidates and run_id.startswith("dataset_"):
        stripped = run_id.replace("dataset_", "", 1)
        candidates = list(eval_dir.glob(f"*{stripped}*.json"))
    if candidates:
        return candidates[0]
    return None


def load_run_jsonl(run_id_or_path: str | Path, repo_root: Path, runs_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    if isinstance(run_id_or_path, Path):
        jsonl_path = run_id_or_path
    else:
        candidate_path = Path(run_id_or_path)
        if candidate_path.exists():
            jsonl_path = candidate_path
        else:
            jsonl_path = None
            if runs_df is not None and "run_id" in runs_df.columns:
                match = runs_df[runs_df["run_id"] == run_id_or_path]
                if not match.empty and "jsonl_path" in match.columns:
                    jsonl_path = match.iloc[0]["jsonl_path"]
            if jsonl_path is None:
                jsonl_path = _find_jsonl_path(str(run_id_or_path), repo_root)

    if jsonl_path is None or not Path(jsonl_path).exists():
        raise FileNotFoundError(f"JSONL not found for run: {run_id_or_path}")

    df = pd.read_json(jsonl_path, lines=True)
    df["image_path"] = df["image_ref"].apply(lambda r: resolve_image_path(r, repo_root))
    df["image_uri"] = df["image_path"].apply(build_image_uri)
    return df


def load_manifest_for_run(
    run_id_or_path: str | Path, repo_root: Path, runs_df: Optional[pd.DataFrame] = None
) -> Optional[dict]:
    if isinstance(run_id_or_path, Path):
        manifest_path = run_id_or_path
    else:
        candidate_path = Path(run_id_or_path)
        if candidate_path.exists():
            manifest_path = candidate_path
        else:
            manifest_path = None
            if runs_df is not None and "run_id" in runs_df.columns:
                match = runs_df[runs_df["run_id"] == run_id_or_path]
                if not match.empty and "manifest_path" in match.columns:
                    manifest_path = match.iloc[0]["manifest_path"]
            if manifest_path is None:
                manifest_path = _find_manifest_path(str(run_id_or_path), repo_root)

    if manifest_path is None or not Path(manifest_path).exists():
        return None

    with Path(manifest_path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def add_derived_fields(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    for col in [
        "label_is_passable",
        "model_is_passable",
        "label_is_transition_area",
        "model_is_transition_area",
    ]:
        if col in df.columns:
            df[col] = df[col].apply(_normalize_bool)

    def cell(row) -> str:
        label = row.get("label_is_passable")
        model = row.get("model_is_passable")
        if label is None or model is None:
            return "UNKNOWN"
        if label and model:
            return "TP"
        if (not label) and model:
            return "FP"
        if (not label) and (not model):
            return "TN"
        return "FN"

    df["confusion_cell"] = df.apply(cell, axis=1)
    df["is_error"] = df["confusion_cell"].isin(["FP", "FN"])

    def mismatch(a, b) -> bool:
        if a is None or b is None:
            return False
        if isinstance(a, float) and np.isnan(a):
            return False
        if isinstance(b, float) and np.isnan(b):
            return False
        return a != b

    if "label_blocker_type" in df.columns and "model_blocker_type" in df.columns:
        df["blocker_mismatch"] = [
            mismatch(a, b) for a, b in zip(df["label_blocker_type"], df["model_blocker_type"])
        ]
    else:
        df["blocker_mismatch"] = False

    if "label_is_transition_area" in df.columns and "model_is_transition_area" in df.columns:
        df["transition_mismatch"] = [
            mismatch(a, b)
            for a, b in zip(df["label_is_transition_area"], df["model_is_transition_area"])
        ]
    else:
        df["transition_mismatch"] = False

    if "label_is_passable" in df.columns and "model_is_passable" in df.columns:
        df["passable_mismatch"] = [
            mismatch(a, b) for a, b in zip(df["label_is_passable"], df["model_is_passable"])
        ]
    else:
        df["passable_mismatch"] = False

    return df


def compute_confusion(
    df: pd.DataFrame, label_col: str = "label_is_passable", pred_col: str = "model_is_passable"
) -> dict:
    if label_col not in df.columns or pred_col not in df.columns:
        return {
            "counts": {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "accuracy": np.nan},
            "matrix": pd.DataFrame([[0, 0], [0, 0]], index=["label_false", "label_true"], columns=["pred_false", "pred_true"]),
        }

    valid = df[[label_col, pred_col]].notna().all(axis=1)
    y_true = df.loc[valid, label_col].astype(bool)
    y_pred = df.loc[valid, pred_col].astype(bool)

    tp = int(((y_true) & (y_pred)).sum())
    fp = int((~y_true & y_pred).sum())
    tn = int((~y_true & ~y_pred).sum())
    fn = int((y_true & ~y_pred).sum())
    total = tp + fp + tn + fn
    accuracy = (tp + tn) / total if total else np.nan

    matrix = pd.DataFrame(
        [[tn, fp], [fn, tp]],
        index=["label_false", "label_true"],
        columns=["pred_false", "pred_true"],
    )

    return {
        "counts": {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "accuracy": accuracy},
        "matrix": matrix,
    }
