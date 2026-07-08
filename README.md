# Visual Handshake Emergency Bridge

## TL;DR: Local Benchmark Startup

Before running local benchmarks, make sure both background services are active:

- Docker Desktop / Docker Engine is running.
- Ollama is running on the Windows host and reachable at `http://localhost:11434`.
- The selected local model is available, for example:

```powershell
ollama pull qwen3-vl:8b
```

Dataset replay benchmark:

```powershell
.\scripts\dataset_benchmark_run.ps1 -NoInteractive -ProviderMode local_ollama -Model qwen3-vl:8b -PromptVersion v9 -RunCount 1 -BenchmarkRunId dataset_local_smoke
```

Live integrated benchmark:

```powershell
.\scripts\stack_start.ps1
.\scripts\live_benchmark_run.ps1 -NoInteractive -ProviderMode local_ollama -Model qwen3-vl:8b -PromptVersion v9 -BenchmarkRunId live_local_smoke -FloorPlanId current_house_graph -ScenarioProfile clean_path -ScenarioStartNodes patient_room_101 -RescueTargetNode main_entrance -EnsureStackRunning true
```

Use `.\scripts\stack_status.ps1` to inspect containers and logs, and
`.\scripts\stack_stop.ps1` to stop the local stack after live benchmarking.

This repository contains the implementation used for the Visual Handshake research
prototype: a simulated emergency-response workflow in which a robot receives a
fall event, plans a route through a care environment, evaluates visual
passability at transitions, and either continues, reroutes, or terminates safely
when no route remains.

The system is a research prototype and benchmark environment. It is not a
clinical deployment package and does not make medical decisions. The implemented
control gate is intentionally binary: a transition is either passable or not
passable. Confidence, reasoning, provider metadata, and label fields are logged
for analysis but do not override the binary navigation decision.

## System Scope

The project connects three runtime domains:

| Domain | Responsibility |
| --- | --- |
| Middleware | Owns topology graphs, route planning, passability verification, retry handling, reroute decisions, and benchmark event logging. |
| ROS 2 Jazzy | Runs the simulated robot execution node and publishes waypoint arrival and transition-image events. |
| Home Assistant | Provides mock environment state and route-actuation endpoints for locks, lights, and services. |

The middleware-first architecture is the canonical implementation. ROS executes
navigation goals, while middleware owns the route and passability decisions.

## Core Runtime Flow

1. A fall event is published on `/fall_detected` with a start node.
2. The middleware orchestrator starts a rescue scenario toward the configured
   target, usually `main_entrance`.
3. The topology service computes the route and returns waypoints plus required
   door and light actions.
4. Middleware applies route-preparation actions through Home Assistant.
5. ROS receives the next waypoint through `/navigate_to_pose`.
6. The simulated robot publishes `/robot/waypoint_arrived`.
7. Before the next edge is traversed, middleware publishes
   `/orchestrator/transition_check_request`.
8. The robot publishes `/robot/transition_check_image` with the selected image
   reference and transition context.
9. Middleware evaluates passability through the configured VLM provider.
10. If `predicted_passable=true`, the route continues.
11. If `predicted_passable=false`, middleware marks the edge blocked and
    computes a reroute.
12. If no route remains, the scenario terminates with a safe no-exit state.

## Repository Layout

| Path | Purpose |
| --- | --- |
| `middleware/` | FastAPI endpoint, provider adapters, topology service, live orchestrator, scenario planner, and benchmark support modules. |
| `ros_workspace/` | ROS 2 Jazzy package containing the simulated robot node and fall-event helper script. |
| `home_assistant/` | Home Assistant compose stack and mock entity configuration. |
| `dataset/` | Annotated transition-image dataset, runtime benchmark output locations, and archived benchmark artifacts. |
| `eval_lab/` | Jupyter notebooks and loader utilities for evaluation-result analysis. |
| `scripts/` | PowerShell orchestration scripts and Python post-processing utilities. |
| `scripts/dataset/` | Dataset labeling, patching, category counting, and image-generation prompt utilities. |
| `SECURITY.md` | Credential-handling policy and local secret file list. |

Generated runtime directories such as ROS build/install/log outputs,
`__pycache__`, local `.env` files, and Home Assistant storage internals should
remain untracked.

## Prerequisites

- Windows PowerShell from the repository root.
- Docker Desktop with Docker Compose.
- Local Ollama on the Windows host when `VLM_PROVIDER=local_ollama`.
- Provider credentials only for remote modes:
  - `OPENAI_API_KEY` for `remote_openai`.
  - `RUNPOD_API_KEY`, `RUNPOD_POD_ID`, and `RUNPOD_BASE_URL` for `remote_runpod`.

ROS 2 Jazzy and Python runtime dependencies are provided by the Docker images in
this repository.

## Configuration

Tracked example files contain placeholders only:

- `middleware/.env.example`
- `ros_workspace/.env.example`
- `home_assistant/config/secrets.yaml.example`

Create local runtime files from the examples as needed:

```powershell
Copy-Item middleware\.env.example middleware\.env
Copy-Item ros_workspace\.env.example ros_workspace\.env
```

Never commit local credential files. See `SECURITY.md` for the full secret policy.

### Provider Modes

| Mode | Backend | Primary variables |
| --- | --- | --- |
| `local_ollama` | Host Ollama API | `OLLAMA_BASE_URL`, `OLLAMA_MODEL` |
| `remote_openai` | OpenAI Responses API | `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_API_KEY` |
| `remote_runpod` | RunPod-hosted Ollama-compatible API | `RUNPOD_BASE_URL`, `RUNPOD_POD_ID`, `RUNPOD_API_KEY`, `RUNPOD_MODEL` |

The final live benchmark path uses prompt versions `v7`, `v8`, `v9`, and `v10`.
`middleware/.env.example` defaults to `PROMPT_VERSION=v9`.

For strict benchmark evaluation, use:

```text
ORCHESTRATOR_BENCHMARK_MODE=true
ALLOW_HEURISTIC_PARSE_FALLBACK=false
```

In strict mode, non-JSON or invalid model output fails closed as
`predicted_passable=false`.

## Quick Start

Start the full simulated stack:

```powershell
.\scripts\stack_start.ps1
```

The script starts Home Assistant, ROS, and middleware, builds the ROS workspace,
waits for middleware health, and launches `sim_robot_node` in the ROS container.

Check status:

```powershell
.\scripts\stack_status.ps1
```

Stop all services:

```powershell
.\scripts\stack_stop.ps1
```

Useful live logs:

```powershell
docker exec ros_jazzy bash -lc 'tail -f /tmp/sim_robot_node.log'
docker logs -f middleware_orchestrator
```

Middleware health endpoint:

```text
http://localhost:8080/health
```

Passability endpoint:

```text
POST http://localhost:8080/verify-transition
```

Expected request fields are `image_ref`, `transition_id`, and
`waypoint_context`. The response includes `predicted_passable`, provider
metadata, parse status, optional model fields, and the raw provider response.

## Canonical Workflows

### Dataset Benchmark

Runs all annotated dataset images through the middleware `/verify-transition`
contract.

```powershell
.\scripts\dataset_benchmark_run.ps1
.\scripts\dataset_benchmark_run.ps1 -NoInteractive -ProviderMode local_ollama -Model qwen3-vl:8b -PromptVersion v9 -RunCount 3 -BenchmarkRunId dataset_local_qwen8b_v9
```

Outputs:

- `dataset/evaluation_results/dataset_all_<run_id>.jsonl`
- `dataset/evaluation_results/run_manifest_dataset_<run_id>.json`
- `dataset/evaluation_results/summary.csv`

These expanded files are runtime outputs and are ignored by Git. The submitted
repository preserves the pre-cleanup dataset benchmark outputs in
`dataset/artifact_archives/evaluation_results_2026-06-29.zip`.

### Concurrent Dataset Benchmark

Runs two isolated middleware instances for side-by-side provider or model
comparison.

```powershell
.\scripts\dataset_benchmark_run_concurrent.ps1
```

The script may create local ignored files `middleware/.env.m1` and
`middleware/.env.m2`.

### Live Integrated Benchmark

Runs the ROS, middleware, and Home Assistant loop as a structured scenario.

```powershell
.\scripts\live_benchmark_run.ps1
.\scripts\live_benchmark_run.ps1 -NoInteractive -ProviderMode local_ollama -Model qwen3-vl:8b -PromptVersion v9 -BenchmarkRunId live_local_qwen8b_v9 -FloorPlanId hospital -ScenarioProfile single_blockage_with_alternative -ScenarioStartNodes patient_room_101 -RescueTargetNode main_entrance -EnsureStackRunning true
```

Outputs:

- `dataset/benchmark_results/live_system/live_all_<run_id>.jsonl`
- `dataset/benchmark_results/live_system/live_success_<run_id>.jsonl`
- `dataset/benchmark_results/live_system/live_failures_<run_id>.jsonl`
- `dataset/benchmark_results/live_system/run_manifest_live_<run_id>.json`
- `dataset/benchmark_results/live_system/summary_live_system.csv`

These expanded files are runtime outputs and are ignored by Git. The submitted
repository preserves the pre-cleanup live-system benchmark outputs in
`dataset/artifact_archives/live_system_results_2026-06-29.zip`.

### Live Matrix Runner

`scripts/run_live_benchmark_matrix.ps1` contains the final multi-model,
multi-prompt, multi-scenario matrix configuration used for repeated live-system
experiments. Review the top-level `$Config` block before running it because it
can execute many long scenarios.

## Archived Benchmark Artifacts

The expanded benchmark result trees are generated output and are not tracked in
the cleaned submission tree. Their contents are retained in compressed form:

| Archive | Source directory | Source file count |
| --- | --- | ---: |
| `dataset/artifact_archives/evaluation_results_2026-06-29.zip` | `dataset/evaluation_results/` | 102 |
| `dataset/artifact_archives/live_system_results_2026-06-29.zip` | `dataset/benchmark_results/live_system/` | 1,994 |

Use the archives for result audit and reproduction evidence. New benchmark runs
will recreate expanded output files in their normal runtime directories.

### Evaluation Notebooks

Use `eval_lab/` for notebook-based analysis:

```powershell
pip install -r eval_lab\requirements.txt
```

Then open:

- `eval_lab/01_eval_overview.ipynb`
- `eval_lab/02_cross_run_compare.ipynb`
- `eval_lab/03_always_wrong_review.ipynb`

## Benchmark Topologies And Scenarios

Implemented floor plans:

| Floor plan id | Description | Typical start node |
| --- | --- | --- |
| `current_house_graph` | Small tree-shaped care-unit graph. | `patient_room_101` |
| `nursing_home` | Larger nursing-home graph with residential wings and alternate corridors. | `resident_room_201` |
| `hospital` | Larger hospital graph with ward loops and alternate paths. | `patient_room_101` |

Implemented scenario profiles:

| Scenario profile | Intended behavior |
| --- | --- |
| `clean_path` | All checked transitions are passable; target should be reached directly. |
| `single_blockage_dead_end` | A planned blockage causes no-exit behavior in the tree graph. |
| `single_blockage_with_alternative` | A planned blockage should trigger one reroute when an alternative path exists. |
| `true_no_exit` | Progressive blocking should terminate safely when no route remains. |
| `cascading_blockage` | Two sequential blockages should trigger repeated rerouting when topology permits. |

The scenario planner validates planned and forced blocked edges against the
selected topology before the run starts.

## Dataset

The canonical label file is `dataset/annotations.json`. It contains 676 labeled
images. Labels use:

- `is_ai_generated`
- `is_transition_area`
- `blocker_type`
- `is_passable`

Label policy:

- A passable sample shows a visible transition area and a clear path.
- A blocked-path sample shows a visible transition area blocked by a door or
  obstacle.
- A dead-end sample has no visible transition point and is not passable.
- `blocker_type` is one of `Door`, `Obstacle`, or `None`.
- If `is_transition_area=false`, then `is_passable=false` and
  `blocker_type=None`.
- If `blocker_type=Door` or `blocker_type=Obstacle`, then
  `is_passable=false`.

Effective category counts:

| Category | Count |
| --- | ---: |
| 1 | 52 |
| 2 | 50 |
| 3 | 50 |
| 4 | 51 |
| 5 | 99 |
| 6 | 51 |
| 7 | 46 |
| 8 | 50 |
| 8-1 | 40 |
| 9 | 50 |
| 10 | 50 |
| 11 | 37 |
| 12 | 50 |

Dataset utility scripts are in `scripts/dataset/`:

- `count_dataset.py`
- `label_images.py`
- `patch_annotations.py`
- `image_generation_prompts.txt`

## Source Map

### Middleware

- `middleware/http_api.py`: FastAPI app exposing `/health` and
  `/verify-transition`.
- `middleware/passability_service.py`: provider-mode selection and provider
  dispatch.
- `middleware/passability_prompt.py`: versioned passability prompts and strict
  benchmark prompt guards.
- `middleware/providers/local_ollama.py`: local Ollama VLM adapter.
- `middleware/providers/remote_openai.py`: OpenAI Responses API adapter.
- `middleware/providers/remote_runpod.py`: RunPod Ollama-compatible adapter.
- `middleware/providers/common.py`: shared provider parsing, strict-mode, and
  image-reference helpers.
- `middleware/topology_service.py`: graph search, route planning, and Home
  Assistant route actions.
- `middleware/floorplans.py`: hospital and nursing-home graph definitions.
- `middleware/orchestration_ros_node.py`: live ROS orchestrator node.
- `middleware/scenario_planner.py`: scenario-profile and blocked-edge planning.
- `middleware/transition_verifier.py`: passability-provider timeout and retry
  policy.
- `middleware/benchmark_events.py`: structured benchmark event formatter.
- `middleware/orchestrator_utils.py`: shared parsing and route-edge helpers.
- `middleware/dataset_benchmark_runner.py`: dataset replay runner.

### ROS Workspace

- `ros_workspace/src/emergency_bridge/emergency_bridge/sim_robot_node.py`:
  simulated robot execution node.
- `ros_workspace/scripts/publish_fall_event.py`: helper for emitting fall-event
  payloads.
- `ros_workspace/src/emergency_bridge/setup.py`: package entry points.
- `ros_workspace/Dockerfile` and `ros_workspace/docker-compose.yml`: ROS runtime
  container.

`mock_robot.py` remains as a legacy reference module. The active runtime entry
point is `sim_robot_node.py`.

### Home Assistant

- `home_assistant/docker-compose.yml`: Home Assistant runtime.
- `home_assistant/config/configuration.yaml`: mock entities and integrations.
- `home_assistant/config/automations.yaml`: automation rules.
- `home_assistant/config/scripts.yaml`: script entities.
- `home_assistant/config/scenes.yaml`: scene definitions.
- `home_assistant/config/secrets.yaml.example`: local secret template.

### Scripts

- `scripts/stack_start.ps1`: start Home Assistant, ROS, and middleware.
- `scripts/stack_status.ps1`: inspect containers and recent logs.
- `scripts/stack_stop.ps1`: stop runtime services.
- `scripts/dataset_benchmark_run.ps1`: dataset benchmark runner.
- `scripts/dataset_benchmark_run_concurrent.ps1`: isolated two-model dataset
  comparison runner.
- `scripts/live_benchmark_run.ps1`: single live-scenario benchmark runner.
- `scripts/run_live_benchmark_matrix.ps1`: full matrix benchmark runner.
- `scripts/middleware_set_local_model.ps1`: local Ollama model switch helper.
- `scripts/middleware_trial_verify.ps1`: ad-hoc `/verify-transition` trial
  logger.
- `scripts/aggregate_benchmark_results.py`: dataset-result aggregation helper.
- `scripts/generate_live_matrix_postprocess_reports.py`: live-matrix
  post-processing helper.
- `scripts/generate_live_matrix_postprocess_reports_v2.py`: extended live-matrix
  reporting helper.
- `scripts/master_recalculator.py`: recalculation helper for benchmark
  summaries.
- `scripts/recover_failed_openai_requests.py`: recovery helper for failed remote
  provider requests; requires `OPENAI_API_KEY` in the environment.

## Development And Submission Hygiene

- Keep core route and passability behavior unchanged unless an experiment
  explicitly requires a new versioned behavior.
- Keep prompt changes versioned through `PROMPT_VERSION`.
- Keep provider credentials and Home Assistant tokens in ignored local files.
- Run a focused syntax check after Python edits:

```powershell
python -m py_compile middleware\*.py middleware\providers\*.py scripts\*.py scripts\dataset\*.py
```

- Scan for unresolved work markers before submission; final submitted code
  should not contain them.
- For live benchmarks, preserve `BENCHMARK_EVENT` logs because the post-run
  scripts derive scenario records from them.

## Security

Credential handling is documented in `SECURITY.md`. In short:

- Do not commit `.env` files.
- Do not commit `home_assistant/config/secrets.yaml`.
- Rotate any credential that was ever committed, shared, or exposed outside the
  local runtime.
