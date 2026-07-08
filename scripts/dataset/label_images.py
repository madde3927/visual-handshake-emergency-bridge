#!/usr/bin/env python3
import json
from pathlib import Path

# --- Configuration ---
REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "dataset"
IMAGES_DIR = DATASET_DIR / "images"
ANNOTATIONS_PATH = DATASET_DIR / "annotations.json"
IMAGE_EXTENSIONS = {".jpg", ".png", ".jpeg"}

# --- File Operations ---
def load_annotations(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError:
        print(f"Warning: {path} is not valid JSON. Starting fresh.")
        return {}
    if not isinstance(data, dict):
        print(f"Warning: {path} is not a JSON object. Starting fresh.")
        return {}
    return data

def save_annotations(path: Path, annotations: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(annotations, file, indent=4, ensure_ascii=False)
        file.write("\n")

def scan_images(images_dir: Path) -> list[str]:
    if not images_dir.exists() or not images_dir.is_dir():
        print(f"Error: Expected a valid image directory at {images_dir}")
        return []
    
    image_files = [
        path.name
        for path in images_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    ]
    image_files.sort()
    return image_files

# --- CLI Helpers ---
def prompt_yes_no(prompt_text: str) -> bool:
    while True:
        answer = input(f"  {prompt_text} (y/n): ").strip().lower()
        if answer in {"y", "yes", "1"}:
            return True
        if answer in {"n", "no", "0"}:
            return False
        print("  Please enter 'y' or 'n'.")

# --- Core Logic Flow ---
def label_image(filename: str) -> dict:
    """Runs the fail-fast logic tree for a single image."""
    # Default State: Assuming dead-end/not-passable until proven otherwise
    annotation = {
        "is_ai_generated": False,
        "is_passable": False,
        "is_transition_area": False,
        "blocker_type": "None"
    }

    # QUESTION 1: Metadata
    annotation["is_ai_generated"] = prompt_yes_no("1. Is this picture AI-generated?")

    # QUESTION 2: Macro Context
    is_transition = prompt_yes_no("2. Is there a visible transition area? (e.g., hallway/threshold)")
    
    if not is_transition:
        print("  -> Logged as Dead End. Moving to next image.")
        return annotation # Fails fast
        
    annotation["is_transition_area"] = True

    # QUESTION 3: Obvious Blocker
    is_door_closed = prompt_yes_no("3. Is the path blocked by a closed door?")
    
    if is_door_closed:
        annotation["blocker_type"] = "Door"
        print("  -> Logged as Blocked (Door). Moving to next image.")
        return annotation # Fails fast

    # QUESTION 4: Detailed Blocker
    is_obstacle = prompt_yes_no("4. Is the path blocked by an obstacle on the floor?")
    
    if is_obstacle:
        annotation["blocker_type"] = "Obstacle"
        print("  -> Logged as Blocked (Obstacle). Moving to next image.")
        return annotation # Fails fast

    # SUCCESS STATE
    annotation["is_passable"] = True
    print("  -> Logged as Passable. Moving to next image.")
    return annotation

# --- Main Application ---
def main() -> None:
    annotations = load_annotations(ANNOTATIONS_PATH)
    image_files = scan_images(IMAGES_DIR)

    if not image_files:
        print("No image files found in the target directory.")
        return

    pending_images = [name for name in image_files if name not in annotations]

    if not pending_images:
        print("All images already have annotations. Nothing to do.")
        return

    print(f"Found {len(image_files)} total image(s).")
    print(f"Pending annotation: {len(pending_images)} image(s).\n")
    print("--- LOGIC RULES ---")
    print("- Fails fast on dead ends, closed doors, or obstacles.")
    print("- Only logs as 'Passable' if it's a clear transition area.")
    print("-------------------\n")

    try:
        for index, filename in enumerate(pending_images, start=1):
            print(f"[{index}/{len(pending_images)}] File: {filename}")
            
            # Execute the logic tree
            entry = label_image(filename)
            
            # Save state
            annotations[filename] = entry
            save_annotations(ANNOTATIONS_PATH, annotations)
            print("-" * 40)

    except KeyboardInterrupt:
        print("\n\nInterrupted by user. Progress up to the last saved image is fully preserved.")
        return

    print("\nDone. All pending images were annotated successfully.")

if __name__ == "__main__":
    main()
