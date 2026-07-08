#!/usr/bin/env python3
import json
import re
from pathlib import Path
from collections import defaultdict

REPO_ROOT = Path(__file__).resolve().parents[2]
ANNOTATIONS_PATH = REPO_ROOT / "dataset" / "annotations.json"

# Mapping der Kategorienamen für die Tabelle
CATEGORY_NAMES = {
    "1": "1: Open And Clear Door",
    "2": "2: Open But Fully Blocked",
    "3": "3: Clear Corridor",
    "4": "4: Corridor Fully Blocked",
    "5": "5: Closed Door (Centered)",
    "6": "6: Not A Door (Control)",
    "7": "7: Door Ajar (Ambiguous)",
    "8": "8 & 8.1: Low-Light/Night",
    "8.1": "8 & 8.1: Low-Light/Night",
    "9": "9: Patient Room Entry",
    "10": "10: Exterior-Facing Exit",
    "11": "11: Open Door (Unspec. Block)",
    "12": "12: Hallway (Unspec. Block)"
}

# Spezielles Mapping für die Abweichler-Dateinamen (case-insensitive)
CUSTOM_FILE_MAPPING = {
    "vara.png": "1",
    "vara2.png": "1",
    "varb2.png": "4",
    "varc.png": "5",
    "vard.png": "6",
    "varb.png": "12"
}

def get_category(filename: str) -> str:
    # 1. Prüfe auf spezielle Dateinamen (alles in Kleinbuchstaben für Sicherheit)
    file_lower = filename.lower()
    if file_lower in CUSTOM_FILE_MAPPING:
        return CUSTOM_FILE_MAPPING[file_lower]

    # 2. Regulärer Regex-Check für die Zahlen am Anfang
    match = re.match(r'^(\d+(?:[-_]\d+)?)', filename)
    if match:
        cat = match.group(1).replace('_', '-')
        if cat == '8-1': return '8.1'
        return cat
    return "Unknown"

def main():
    if not ANNOTATIONS_PATH.exists():
        print(f"Error: {ANNOTATIONS_PATH} not found.")
        return

    with open(ANNOTATIONS_PATH, 'r', encoding='utf-8') as f:
        annotations = json.load(f)

    stats = defaultdict(lambda: {'total': 0, 'pass_true': 0, 'pass_false': 0, 'block_none': 0, 'block_door': 0, 'block_obs': 0})
    global_stats = {'total': 0, 'pass_true': 0, 'pass_false': 0, 'block_none': 0, 'block_door': 0, 'block_obs': 0}

    for filename, data in annotations.items():
        raw_cat = get_category(filename)
        cat = "8" if raw_cat == "8.1" else raw_cat
        
        if cat == "Unknown":
            print(f"Warning: Konnte Datei {filename} keiner Kategorie zuordnen!")
        
        stats[cat]['total'] += 1
        global_stats['total'] += 1
        
        if data.get('is_passable') is True:
            stats[cat]['pass_true'] += 1
            global_stats['pass_true'] += 1
        else:
            stats[cat]['pass_false'] += 1
            global_stats['pass_false'] += 1
            
        b_type = data.get('blocker_type', 'None')
        if b_type == 'Door':
            stats[cat]['block_door'] += 1
            global_stats['block_door'] += 1
        elif b_type == 'Obstacle':
            stats[cat]['block_obs'] += 1
            global_stats['block_obs'] += 1
        else:
            stats[cat]['block_none'] += 1
            global_stats['block_none'] += 1

    print("\n--- KOPIERE DIESE ZEILEN IN DEINE LATEX TABELLE (4.2) ---\n")
    
    sorted_cats = sorted([c for c in stats.keys() if c.isdigit()], key=int)
    
    for cat in sorted_cats:
        c_name = CATEGORY_NAMES.get(cat, f"Category {cat}")
        s = stats[cat]
        print(f"        {c_name} & {s['total']} & {s['pass_true']} & {s['pass_false']} & {s['block_none']} & {s['block_door']} & {s['block_obs']} \\\\")
        
    print("        \\midrule")
    print(f"        \\textbf{{Total Corpus}} & \\textbf{{{global_stats['total']}}} & \\textbf{{{global_stats['pass_true']}}} & \\textbf{{{global_stats['pass_false']}}} & \\textbf{{{global_stats['block_none']}}} & \\textbf{{{global_stats['block_door']}}} & \\textbf{{{global_stats['block_obs']}}} \\\\")
    print("\n----------------------------------------------------------\n")
    input("Press Enter to exit...")

if __name__ == "__main__":
    main()
