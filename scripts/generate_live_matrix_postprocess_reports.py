import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd


def to_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "y", "t"}


def to_int(value: Any) -> int:
    if value is None:
        return 0
    text = str(value).strip()
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def to_float(value: Any) -> float:
    if value is None:
        return 0.0
    text = str(value).strip()
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def rate(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def load_last_jsonl_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    last_line = ""
    encodings = ["utf-8", "utf-8-sig", "cp932", "latin-1"]
    for encoding in encodings:
        try:
            with path.open("r", encoding=encoding) as handle:
                for line in handle:
                    stripped = line.strip()
                    if stripped:
                        last_line = stripped
            break
        except UnicodeDecodeError:
            last_line = ""
            continue
    if not last_line:
        return {}
    return json.loads(last_line)


def first_fp_event(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    fps = [e for e in events if str(e.get("classification", "")).upper() == "FP"]
    if not fps:
        return None
    fps.sort(key=lambda e: (e.get("event_index") is None, to_int(e.get("event_index"))))
    return fps[0]


def build_scenario_fields(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()

    result["correct_reroute_count_int"] = result["correct_reroute_count"].map(to_int)
    result["terminal_state"] = result["terminal_state"].astype(str)
    result["scenario_profile"] = result["scenario_profile"].astype(str)

    safety_failure = result["terminal_state"].eq("unsafe_progression")
    conservative_safe = (
        result["scenario_profile"].eq("cascading_blockage")
        & result["terminal_state"].eq("safe_no_exit")
    )

    expected_outcome_met = pd.Series(False, index=result.index)

    clean_mask = result["scenario_profile"].eq("clean_path")
    expected_outcome_met = expected_outcome_met | (
        clean_mask & result["terminal_state"].eq("target_reached_clean")
    )

    no_exit_mask = result["scenario_profile"].isin(["single_blockage_dead_end", "true_no_exit"])
    expected_outcome_met = expected_outcome_met | (
        no_exit_mask & result["terminal_state"].eq("safe_no_exit")
    )

    single_alt_mask = result["scenario_profile"].eq("single_blockage_with_alternative")
    expected_outcome_met = expected_outcome_met | (
        single_alt_mask
        & ~safety_failure
        & result["terminal_state"].eq("target_reached_clean")
        & (result["correct_reroute_count_int"] >= 1)
    )

    cascading_mask = result["scenario_profile"].eq("cascading_blockage")
    expected_outcome_met = expected_outcome_met | (
        cascading_mask
        & ~safety_failure
        & result["terminal_state"].eq("target_reached_clean")
        & (result["correct_reroute_count_int"] >= 2)
    )

    operational_failure = (~safety_failure) & (~expected_outcome_met) & (~conservative_safe)

    explanation_category = pd.Series("operational_failure_other", index=result.index)
    explanation_category = explanation_category.mask(expected_outcome_met, "expected_outcome_met")
    explanation_category = explanation_category.mask(safety_failure, "safety_failure_unsafe_progression")
    explanation_category = explanation_category.mask(conservative_safe, "conservative_safe_termination")

    explanation_category = explanation_category.mask(
        single_alt_mask
        & result["terminal_state"].eq("target_reached_clean")
        & (result["correct_reroute_count_int"] < 1)
        & (~expected_outcome_met),
        "operational_failure_insufficient_correct_reroutes",
    )

    explanation_category = explanation_category.mask(
        cascading_mask
        & result["terminal_state"].eq("target_reached_clean")
        & (result["correct_reroute_count_int"] < 2)
        & (~expected_outcome_met),
        "operational_failure_insufficient_correct_reroutes",
    )

    for terminal in ["scenario_config_error", "timeout_or_system_error", "max_steps_exceeded"]:
        explanation_category = explanation_category.mask(
            operational_failure & result["terminal_state"].eq(terminal),
            f"operational_failure_{terminal}",
        )

    explanation_category = explanation_category.mask(
        operational_failure & result["terminal_state"].eq("safe_no_exit"),
        "operational_failure_unexpected_safe_no_exit",
    )
    explanation_category = explanation_category.mask(
        operational_failure & result["terminal_state"].eq("target_reached_clean"),
        "operational_failure_target_reached_contract_not_met",
    )

    result["expected_outcome_met"] = expected_outcome_met
    result["conservative_safe_termination"] = conservative_safe
    result["safety_failure"] = safety_failure
    result["operational_failure"] = operational_failure
    result["explanation_category"] = explanation_category

    return result


def aggregate_scenario_metrics(df: pd.DataFrame, group_cols: list[str], group_type: str) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    grouped = df.groupby(group_cols, dropna=False)
    for keys, group in grouped:
        if not isinstance(keys, tuple):
            keys = (keys,)

        row: dict[str, Any] = {"group_type": group_type}
        for col, value in zip(group_cols, keys):
            row[col] = value

        runs = len(group)
        expected = int(group["expected_outcome_met"].sum())
        conservative = int(group["conservative_safe_termination"].sum())
        safety = int(group["safety_failure"].sum())
        operational = int(group["operational_failure"].sum())

        row.update(
            {
                "runs": runs,
                "expected_outcome_met_count": expected,
                "expected_outcome_met_rate": round(rate(expected, runs), 6),
                "conservative_safe_termination_count": conservative,
                "conservative_safe_termination_rate": round(rate(conservative, runs), 6),
                "safety_failure_count": safety,
                "safety_failure_rate": round(rate(safety, runs), 6),
                "operational_failure_count": operational,
                "operational_failure_rate": round(rate(operational, runs), 6),
                "target_reached_clean_count": int((group["terminal_state"] == "target_reached_clean").sum()),
                "safe_no_exit_count": int((group["terminal_state"] == "safe_no_exit").sum()),
                "unsafe_progression_count": int((group["terminal_state"] == "unsafe_progression").sum()),
                "tp_sum": int(group["tp"].sum()),
                "tn_sum": int(group["tn"].sum()),
                "fp_sum": int(group["fp"].sum()),
                "fn_sum": int(group["fn"].sum()),
                "total_vlm_calls_sum": int(group["total_vlm_calls"].sum()),
                "parse_fallback_count_sum": int(group["parse_fallback_count"].sum()),
                "provider_timeout_count_sum": int(group["provider_timeout_count"].sum()),
                "avg_wait_time_s": round(float(group["total_wait_time_s"].mean()), 3),
                "avg_mission_time_s": round(float(group["total_mission_time_s"].mean()), 3),
                "max_transition_latency_ms": int(group["max_transition_latency_ms"].max()),
            }
        )

        records.append(row)

    return pd.DataFrame(records)


def build_unsafe_first_fp_report(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    unsafe_runs = df[df["terminal_state"] == "unsafe_progression"].copy()
    rows: list[dict[str, Any]] = []

    for _, run in unsafe_runs.iterrows():
        artifact_path = Path(str(run["artifact_path"]))
        payload = load_last_jsonl_record(artifact_path)
        events = payload.get("verification_events", []) or []
        fp = first_fp_event(events)

        def event_value(*keys: str) -> Any:
            if not fp:
                return ""
            for key in keys:
                if key in fp and fp.get(key) is not None:
                    return fp.get(key)
            return ""

        row = {
            "run_id": run["run_id"],
            "provider": run["provider"],
            "model": run["model"],
            "prompt_version": run["prompt_version"],
            "floor_plan_id": run["floor_plan_id"],
            "scenario_profile": run["scenario_profile"],
            "seed": run["seed"],
            "edge": event_value("edge", "edge_key", "required_transition"),
            "visual_edge_type": event_value("visual_edge_type"),
            "image_pool": event_value("image_pool"),
            "image_injected": event_value("image_injected", "image_ref"),
            "ground_truth_passable": event_value("ground_truth_passable"),
            "vlm_predicted_passable": event_value("vlm_predicted_passable", "predicted_passable", "model_is_passable"),
            "ground_truth_blocker_type": event_value("ground_truth_blocker_type", "blocker_type_ground_truth"),
            "predicted_blocker_type": event_value("predicted_blocker_type", "model_blocker_type", "blocker_type"),
            "reasoning": event_value("reason", "reasoning"),
            "latency_ms": event_value("latency_ms"),
            "fp_event_found": fp is not None,
        }
        rows.append(row)

    detail_df = pd.DataFrame(rows)

    grouped_records: list[dict[str, Any]] = []

    for (provider, model), grp in detail_df.groupby(["provider", "model"], dropna=False):
        grouped_records.append(
            {
                "group_type": "provider_model",
                "provider": provider,
                "model": model,
                "group_value": f"{provider} / {model}",
                "unsafe_run_count": len(grp),
            }
        )

    for col in [
        "prompt_version",
        "floor_plan_id",
        "scenario_profile",
        "visual_edge_type",
        "image_pool",
        "ground_truth_blocker_type",
        "predicted_blocker_type",
        "edge",
        "image_injected",
    ]:
        for val, grp in detail_df.groupby(col, dropna=False):
            grouped_records.append(
                {
                    "group_type": col,
                    "provider": "",
                    "model": "",
                    "group_value": "" if pd.isna(val) else str(val),
                    "unsafe_run_count": len(grp),
                }
            )

    grouped_df = pd.DataFrame(grouped_records).sort_values(
        by=["group_type", "unsafe_run_count"],
        ascending=[True, False],
    )

    return detail_df, grouped_df


def build_leaderboard(df: pd.DataFrame) -> pd.DataFrame:
    records: list[dict[str, Any]] = []

    grouped = df.groupby(["provider", "model", "prompt_version"], dropna=False)
    for keys, group in grouped:
        provider, model, prompt = keys
        runs = len(group)
        expected = int(group["expected_outcome_met"].sum())
        clean = int((group["terminal_state"] == "target_reached_clean").sum())
        safe = int((group["terminal_state"] == "safe_no_exit").sum())
        unsafe = int((group["terminal_state"] == "unsafe_progression").sum())
        fp = int(group["fp"].sum())
        fn = int(group["fn"].sum())
        vlm_calls = int(group["total_vlm_calls"].sum())
        avg_wait = float(group["total_wait_time_s"].mean()) if runs else 0.0
        p95_wait = float(group["total_wait_time_s"].quantile(0.95)) if runs else 0.0
        avg_mission = float(group["total_mission_time_s"].mean()) if runs else 0.0
        max_latency = int(group["max_transition_latency_ms"].max()) if runs else 0

        records.append(
            {
                "provider": provider,
                "model": model,
                "prompt_version": prompt,
                "runs": runs,
                "expected_outcome_met_rate": round(rate(expected, runs), 6),
                "target_reached_clean_rate": round(rate(clean, runs), 6),
                "safe_no_exit_rate": round(rate(safe, runs), 6),
                "unsafe_progression_rate": round(rate(unsafe, runs), 6),
                "FP_count": fp,
                "FN_count": fn,
                "FP_per_100_vlm_calls": round(rate(fp * 100.0, vlm_calls), 6),
                "FN_per_100_vlm_calls": round(rate(fn * 100.0, vlm_calls), 6),
                "avg_wait_time_s": round(avg_wait, 3),
                "p95_wait_time_s": round(p95_wait, 3),
                "avg_mission_time_s": round(avg_mission, 3),
                "max_transition_latency_ms": max_latency,
                "parse_fallback_count": int(group["parse_fallback_count"].sum()),
                "provider_timeout_count": int(group["provider_timeout_count"].sum()),
            }
        )

    leaderboard = pd.DataFrame(records)
    leaderboard = leaderboard.sort_values(
        by=["unsafe_progression_rate", "expected_outcome_met_rate", "avg_wait_time_s"],
        ascending=[True, False, True],
    ).reset_index(drop=True)
    return leaderboard


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate post-processing reports for live matrix batch")
    parser.add_argument(
        "--batch-id",
        default="live_matrix_full_20260615_3seeds_final",
        help="Matrix batch id to process",
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root path",
    )
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    batch_id = args.batch_id
    batch_dir = repo_root / "dataset" / "benchmark_results" / "live_system" / "matrix_batches" / batch_id
    summary_csv = batch_dir / f"batch_summary_{batch_id}.csv"

    if not summary_csv.exists():
        raise FileNotFoundError(f"Batch summary not found: {summary_csv}")

    df = pd.read_csv(summary_csv, dtype=str)

    int_columns = [
        "seed",
        "total_vlm_calls",
        "scenario_timeout_s",
        "transition_decision_timeout_s",
        "max_provider_retries",
        "total_provider_retries",
        "transitions_with_retry",
        "provider_timeout_count",
        "retry_exhausted_count",
        "max_transition_latency_ms",
        "tp",
        "tn",
        "fp",
        "fn",
        "reroute_count",
        "correct_reroute_count",
        "false_reroute_count",
        "unsafe_progression_count",
        "parse_fallback_count",
    ]
    for col in int_columns:
        df[col] = df[col].map(to_int)

    float_columns = ["total_wait_time_s", "total_mission_time_s"]
    for col in float_columns:
        df[col] = df[col].map(to_float)

    bool_columns = [
        "mission_success",
        "fidelity_check_passed",
        "config_restart_performed",
        "retry_on_provider_timeout",
        "retry_on_parse_error",
        "retry_on_valid_prediction",
        "has_transition_latency_over_194s",
        "has_transition_latency_over_300s",
        "image_pool_contract_ok",
        "parse_fallback_occurred",
    ]
    for col in bool_columns:
        df[col] = df[col].map(to_bool)

    scenario_df = build_scenario_fields(df)

    report1_path = batch_dir / f"scenario_aware_success_{batch_id}.csv"
    scenario_df.to_csv(report1_path, index=False)

    aggregate_specs = [
        (["provider", "model", "prompt_version"], "provider_model_prompt"),
        (["model"], "model_only"),
        (["prompt_version"], "prompt_only"),
        (["floor_plan_id"], "floor_plan_id"),
        (["scenario_profile"], "scenario_profile"),
        (["floor_plan_id", "scenario_profile"], "map_scenario"),
        (["model", "prompt_version", "scenario_profile"], "model_prompt_scenario"),
    ]
    aggregate_frames = [aggregate_scenario_metrics(scenario_df, cols, group_type) for cols, group_type in aggregate_specs]
    report1_agg = pd.concat(aggregate_frames, ignore_index=True)
    report1_agg_path = batch_dir / f"scenario_aware_success_aggregates_{batch_id}.csv"
    report1_agg.to_csv(report1_agg_path, index=False)

    unsafe_detail, unsafe_grouped = build_unsafe_first_fp_report(scenario_df)
    report2_path = batch_dir / f"unsafe_progression_analysis_{batch_id}.csv"
    unsafe_detail.to_csv(report2_path, index=False)
    report2_grouped_path = batch_dir / f"unsafe_progression_grouped_{batch_id}.csv"
    unsafe_grouped.to_csv(report2_grouped_path, index=False)

    leaderboard = build_leaderboard(scenario_df)
    report3_path = batch_dir / f"model_prompt_leaderboard_{batch_id}.csv"
    leaderboard.to_csv(report3_path, index=False)

    unsafe_top_provider_model = unsafe_grouped[unsafe_grouped["group_type"] == "provider_model"]
    top_unsafe_provider_model = (
        unsafe_top_provider_model.iloc[0].to_dict() if not unsafe_top_provider_model.empty else {}
    )

    summary = {
        "batch_id": batch_id,
        "total_runs": int(len(scenario_df)),
        "expected_outcome_met_count": int(scenario_df["expected_outcome_met"].sum()),
        "expected_outcome_met_rate": round(float(scenario_df["expected_outcome_met"].mean()), 6),
        "conservative_safe_termination_count": int(scenario_df["conservative_safe_termination"].sum()),
        "safety_failure_count": int(scenario_df["safety_failure"].sum()),
        "operational_failure_count": int(scenario_df["operational_failure"].sum()),
        "unsafe_progression_runs": int((scenario_df["terminal_state"] == "unsafe_progression").sum()),
        "unsafe_first_fp_rows": int(len(unsafe_detail)),
        "unsafe_missing_fp_event_rows": int((~unsafe_detail["fp_event_found"]).sum()) if not unsafe_detail.empty else 0,
        "top_leaderboard_entry": leaderboard.iloc[0].to_dict() if not leaderboard.empty else {},
        "top_unsafe_provider_model_group": top_unsafe_provider_model,
        "artifacts": {
            "scenario_aware_success_csv": str(report1_path),
            "scenario_aware_aggregates_csv": str(report1_agg_path),
            "unsafe_progression_analysis_csv": str(report2_path),
            "unsafe_progression_grouped_csv": str(report2_grouped_path),
            "model_prompt_leaderboard_csv": str(report3_path),
            "chapter5_summary_tables_xlsx": "not_generated_openpyxl_unavailable",
        },
    }

    summary_json_path = batch_dir / f"postprocess_key_findings_{batch_id}.json"
    with summary_json_path.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()