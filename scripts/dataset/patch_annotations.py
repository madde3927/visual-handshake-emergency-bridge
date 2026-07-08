#!/usr/bin/env python3
import json
from pathlib import Path

# --- Configuration ---
REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
ANNOTATIONS_PATH = DATASET_DIR / "annotations.json"

def load_annotations(path: Path) -> dict:
    if not path.exists():
        print(f"Error: Could not find annotations at {path}")
        return {}
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)

def save_annotations(path: Path, annotations: dict) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump(annotations, file, indent=4, ensure_ascii=False)
        file.write("\n")

def prompt_door_or_corridor(filename: str) -> str:
    print(f"\n[?] Image: {filename}")
    while True:
        answer = input(" Is this an open DOOR (d) or a clear CORRIDOR/NONE (c)? [d/c]: ").strip().lower()
        if answer in {"d", "door"}:
            return "Door"
        if answer in {"c", "corridor", "none", "n"}:
            return "None"
        print(" Invalid input. Please enter 'd' for Door or 'c' for Corridor.")

def main():
    annotations = load_annotations(ANNOTATIONS_PATH)
    if not annotations:
        return

    # Find all annotations that are passable and have blocker_type "None" or missing
    needs_patching = []
    for filename, data in annotations.items():
        if data.get("is_passable") is True and data.get("blocker_type", "None") == "None":
            needs_patching.append(filename)

    if not needs_patching:
        print("All passable images already have specific blocker types. Nothing to patch.")
        return

    print(f"Found {len(needs_patching)} passable image(s) needing transition context (Door vs Corridor).")
    
    try:
        for idx, filename in enumerate(needs_patching, 1):
            print(f"\n--- Progress: {idx}/{len(needs_patching)} ---")
            
            # Ask user and update
            new_type = prompt_door_or_corridor(filename)
            annotations[filename]["blocker_type"] = new_type
            
            # Save immediately after every change to prevent data loss
            save_annotations(ANNOTATIONS_PATH, annotations)

    except KeyboardInterrupt:
        print("\n\nProcess interrupted. All progress up to this point has been saved.")
        return

    print("\nPatching complete! Your dataset is now ready for context-aware injection.")

if __name__ == "__main__":
    main()
