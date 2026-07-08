# Archived Benchmark Artifacts

Expanded benchmark output files are generated artifacts and are ignored by Git.
The compressed archives in this directory preserve the benchmark outputs that
were present before repository submission cleanup.

## Archives

| Archive | Source directory | Source file count |
| --- | --- | ---: |
| `evaluation_results_2026-06-29.zip` | `dataset/evaluation_results/` | 102 |
| `live_system_results_2026-06-29.zip` | `dataset/benchmark_results/live_system/` | 1,994 |

Use `Expand-Archive` or another zip tool to inspect the raw JSONL, JSON, and CSV
outputs when reproducing or auditing the reported benchmark results.
