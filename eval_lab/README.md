# Eval Lab Toolkit

Eval Lab is a Jupyter-first analysis space for evaluation_results. It loads JSONL runs and summary.csv, computes confusion metrics, and lets you inspect errors with thumbnails and file links.

## What you get
- Single-run analysis notebook with confusion matrix, blocker/transition mismatch breakdowns, and image review.
- Cross-run comparison notebook for prompt/provider comparisons using summary.csv and JSONL data.

## Setup
1. Install dependencies in your preferred Python environment:
   - `pip install -r eval_lab/requirements.txt`
2. Open the notebooks in eval_lab:
   - 01_eval_overview.ipynb
   - 02_cross_run_compare.ipynb

## Notes
- The loader maps container paths like /dataset/images/... to the local dataset/images folder.
- Export helpers are optional and only run when called in the notebook.
