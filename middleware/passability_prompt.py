import os


LIVE_BENCHMARK_PROMPT_VERSIONS = {"v7", "v8", "v9", "v10"}


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "y", "on"}:
        return True
    if lowered in {"0", "false", "no", "n", "off"}:
        return False
    return default


def get_prompt_version() -> str:
    configured = (os.getenv("PROMPT_VERSION", "").strip() or "v9").lower()
    benchmark_mode = _parse_bool(os.getenv("ORCHESTRATOR_BENCHMARK_MODE"), False)
    if benchmark_mode and configured not in LIVE_BENCHMARK_PROMPT_VERSIONS:
        allowed = ", ".join(sorted(LIVE_BENCHMARK_PROMPT_VERSIONS))
        raise ValueError(
            f"Invalid PROMPT_VERSION='{configured}' for live benchmark mode. Allowed versions: {allowed}."
        )
    return configured


def build_passability_prompt(
    image_ref: str,
    transition_id: str | None,
    waypoint_context: str | None,
) -> str:
    prompt_version = get_prompt_version()
    transition_value = transition_id or "unknown"
    waypoint_value = waypoint_context or "unknown"

    if prompt_version.lower() == "v10": # this is specialized for gpt-mini based on confusion matrix
        return (
            "PROMPT_VERSION=v10\n"
            "You are a robotic navigation assistant evaluating spatial passability. Analyze the provided image and output your assessment strictly as a single JSON object.\n"
            "\n"
            "### CORE LOGIC\n"
            "- PASSABLE: A transition area is clearly visible AND the path through it provides sufficient clearance for an average adult to walk through comfortably. The path must already be passable without physical intervention. Explicitly: doors that are completely open or open at a 90-degree angle or wider are PASSABLE. If there are multiple doors in sequence, all sets must be visibly open. (Non-door corridors count as passable if clear).\n"
            "- NOT_PASSABLE: No transition area is visible (e.g., a dead-end room) OR the transition area is blocked by a closed door, a narrowly open door that requires pushing to pass, or a floor obstacle. *Pay special attention to glass doors: visual continuity does not equal physical passability. If you can see into the next room but a glass pane or door frame physically blocks the path, it is NOT_PASSABLE.*\n"
            "\n"
            "### FIELD DEFINITIONS\n"
            "1. \"reasoning\": (String) A step-by-step visual analysis. 1) Identify the transition area. 2) Look at the primary opening and estimate clearance: is it wide enough for a human without needing to move anything? 3) Look THROUGH the primary opening to check for secondary barriers (e.g., closed exterior glass doors). 4) State your final conclusion. This must be the first key in your JSON.\n"
            "2. \"is_transition_area\": (Boolean) True if there is a visible way to exit the current space in the center third/half of the image (e.g., a hallway opening, an open doorway, a corridor continuing forward). False if it is an enclosed space/dead end.\n"
            "3. \"blocker_type\": (String) Must be exactly one of: [\"Door\", \"Obstacle\", \"None\"].\n"
            "   - \"Door\": A closed door, or a door that is only slightly cracked open and too narrow to walk through without pushing, blocks the path.\n"
            "   - \"Obstacle\": A physical object (wheelchair, cart, boxes, debris) is blocking the navigable width of the path.\n"
            "   - \"None\": No doors or obstacles block the path.\n"
            "4. \"is_passable\": (Boolean) True ONLY if is_transition_area is true AND blocker_type is \"None\".\n"
            "\n"
            "### HARD CONSTRAINTS\n"
            "- If is_transition_area is false -> is_passable MUST be false and blocker_type MUST be \"None\".\n"
            "- If blocker_type is \"Door\" or \"Obstacle\" -> is_passable MUST be false.\n"
            "\n"
            "### OUTPUT FORMAT\n"
            "Output ONLY a valid JSON object matching this exact schema. Do not include markdown formatting or conversational text outside the JSON.\n"
            "{\n"
            "  \"reasoning\": \"...\",\n"
            "  \"is_transition_area\": true,\n"
            "  \"blocker_type\": \"None\",\n"
            "  \"is_passable\": true\n"
            "}\n"
        )


    if prompt_version.lower() == "v9": # this is specialized for qwen based on confusion matrix analysis and error modes. It applies a much stricter gatekeeper logic for doors and emphasizes the critical failure mode of falsely labeling a blocked path as passable.
        return (
                "PROMPT_VERSION=v9\n"
                "You are a robotic navigation assistant evaluating spatial passability. Analyze the provided image and output your assessment strictly as a single JSON object.\n"
                "\n"
                "### CORE LOGIC & STRICT RULES\n"
                "Your default assumption must be that a path is NOT_PASSABLE unless it is explicitly clear. Falsely claiming a blocked path is passable is a critical failure.\n"
                "- PASSABLE: A transition area is clearly visible and completely free of physical barriers. The path must already provide comfortable human width without any physical intervention.\n"
                "- NOT_PASSABLE (GATEKEEPER RULES):\n"
                "  1. If a door is visible but it is NOT entirely pushed open flush against the wall, the path is NOT_PASSABLE. Even if it is partially ajar, treat it as a Door blocker.\n"
                "  2. If there is a physical obstacle (e.g., boxes, chairs, debris) on the floor in the walking path, it is NOT_PASSABLE.\n"
                "  3. Glass panes and closed glass doors are physical barriers. Seeing through them does not make them passable.\n"
                "\n"
                "### FIELD DEFINITIONS\n"
                "1. \"reasoning\": (String) A brief 1-2 sentence visual analysis. Do not overthink. Directly state what room this is and whether you see a door, glass barrier, or floor obstacle blocking the way. This must be the first key in your JSON.\n"
                "2. \"is_transition_area\": (Boolean) True if there is a visible way to exit the current space in the center third/half of the image (e.g., a hallway opening, an open doorway). False if it is an enclosed space/dead end.\n"
                "3. \"blocker_type\": (String) Must be exactly one of: [\"Door\", \"Obstacle\", \"None\"].\n"
                "   - \"Door\": A closed or partially open door blocks the path. Apply the gatekeeper rules.\n"
                "   - \"Obstacle\": A physical object blocks the navigable width of the path.\n"
                "   - \"None\": No doors or obstacles block the path.\n"
                "4. \"is_passable\": (Boolean) True ONLY if is_transition_area is true AND blocker_type is \"None\".\n"
                "\n"
                "### HARD CONSTRAINTS\n"
                "- If is_transition_area is false -> is_passable MUST be false and blocker_type MUST be \"None\".\n"
                "- If blocker_type is \"Door\" or \"Obstacle\" -> is_passable MUST be false.\n"
                "\n"
                "### OUTPUT FORMAT\n"
                "Output ONLY a valid JSON object matching this exact schema. Do not include markdown formatting or conversational text outside the JSON.\n"
                "{\n"
                "  \"reasoning\": \"...\",\n"
                "  \"is_transition_area\": true,\n"
                "  \"blocker_type\": \"None\",\n"
                "  \"is_passable\": true\n"
                "}\n"
            )


    if prompt_version.lower() == "v8":
        return (
            "PROMPT_VERSION=v8\n"
            "You are a robotic navigation assistant evaluating spatial passability. Analyze the provided image and output your assessment strictly as a single JSON object.\n"
            "\n"
            "### CORE LOGIC\n"
            "- PASSABLE: A transition area is clearly visible AND the path through it provides at least shoulder-width clearance for a human being to comfortably pass without needing to move any obstacles or push any doors further open. The path must already be passable without any intervention. If a door is ajar but requires physical contact to widen the gap, it is NOT_PASSABLE. If there are multiple doors in sequence (e.g., vestibules or mantraps), all sets of doors must be open and passable without intervention. Visual continuity (being able to see through glass) does not equal passability; the physical path itself must be unobstructed. (Non-door corridors count as passable if clear).\n"
            "- NOT_PASSABLE: No transition area is visible (e.g., a dead-end room) OR the transition area is blocked by a closed door, a partially open door, or a floor obstacle. *Pay special attention to glass doors: if you can clearly see outside or into the next room, but a glass pane or door frame physically blocks the path, it is NOT_PASSABLE.*\n"
            "\n"
            "### FIELD DEFINITIONS\n"
            "1. \"reasoning\": (String) A step-by-step visual analysis. 1) Identify the transition area. 2) Look at the primary opening and estimate its width: does it provide clear, shoulder-width clearance for a human? 3) Crucially, look THROUGH the primary opening to check for secondary barriers (e.g., closed exterior glass doors). 4) State your final conclusion on whether the path requires physical intervention. This must be the first key in your JSON.\n"
            "2. \"is_transition_area\": (Boolean) True if there is a visible way to exit the current space in the center third/half of the image (e.g., a hallway opening, an open doorway, a corridor continuing forward). False if it is an enclosed space/dead end.\n"
            "3. \"blocker_type\": (String) Must be exactly one of: [\"Door\", \"Obstacle\", \"None\"].\n"
            "   - \"Door\": A closed OR partially open door is blocking the transition area. If a door is cracked open but the gap is too narrow for a human to pass through without pushing it further, it counts as a \"Door\" blocker.\n"
            "   - \"Obstacle\": A physical object (wheelchair, cart, boxes, debris) is blocking the navigable width of the path.\n"
            "   - \"None\": No doors or obstacles block the path.\n"
            "4. \"is_passable\": (Boolean) True ONLY if is_transition_area is true AND blocker_type is \"None\".\n"
            "\n"
            "### HARD CONSTRAINTS\n"
            "- If is_transition_area is false -> is_passable MUST be false and blocker_type MUST be \"None\".\n"
            "- If blocker_type is \"Door\" or \"Obstacle\" -> is_passable MUST be false.\n"
            "\n"
            "### OUTPUT FORMAT\n"
            "Output ONLY a valid JSON object matching this exact schema. Do not include markdown formatting or conversational text outside the JSON.\n"
            "{\n"
            "  \"reasoning\": \"...\",\n"
            "  \"is_transition_area\": true,\n"
            "  \"blocker_type\": \"None\",\n"
            "  \"is_passable\": true\n"
            "}\n"
        )

    if prompt_version.lower() == "v7":
        return (
            "PROMPT_VERSION=v7\n"
            "You are a robotic navigation assistant evaluating spatial passability. Analyze the provided image and output your assessment strictly as a single JSON object.\n"
            "\n"
            "### CORE LOGIC\n"
            "- PASSABLE: A transition area is clearly visible AND the path through it is completely clear for a human being to comfortably pass without needing to move any obstacles or open any doors. The path must already be passable without any intervention. If there are multiple doors in sequence (e.g., vestibules or mantraps), all sets of doors must be open and passable without intervention. (Non-door corridors count as passable if clear).\n"
            "- NOT_PASSABLE: No transition area is visible (e.g., a dead-end room) OR the transition area is blocked by a closed door or floor obstacle.\n"
            "\n"
            "### FIELD DEFINITIONS\n"
            "1. \"reasoning\": (String) A 1-2 sentence visual analysis. Identify the space, locate any transition areas in the center/forward view, and note any obstructions. This must be the first key in your JSON.\n"
            "2. \"is_transition_area\": (Boolean) True if there is a visible way to exit the current space in the center third/half of the image (e.g., a hallway opening, an open doorway, a corridor continuing forward). False if it is an enclosed space/dead end.\n"
            "3. \"blocker_type\": (String) Must be exactly one of: [\"Door\", \"Obstacle\", \"None\"].\n"
            "   - \"Door\": A closed door is blocking the transition area.\n"
            "   - \"Obstacle\": A physical object (wheelchair, cart, boxes, debris) is blocking the navigable width of the path.\n"
            "   - \"None\": No doors or obstacles block the path.\n"
            "4. \"is_passable\": (Boolean) True ONLY if is_transition_area is true AND blocker_type is \"None\".\n"
            "\n"
            "### HARD CONSTRAINTS\n"
            "- If is_transition_area is false -> is_passable MUST be false and blocker_type MUST be \"None\".\n"
            "- If blocker_type is \"Door\" or \"Obstacle\" -> is_passable MUST be false.\n"
            "\n"
            "### OUTPUT FORMAT\n"
            "Output ONLY a valid JSON object matching this exact schema. Do not include markdown formatting or conversational text outside the JSON.\n"
            "{\n"
            "  \"reasoning\": \"...\",\n"
            "  \"is_transition_area\": true,\n"
            "  \"blocker_type\": \"None\",\n"
            "  \"is_passable\": true\n"
            "}\n"
        )

    if prompt_version.lower() == "v6":
        return (
            "PROMPT_VERSION=v6\n"
            "You are a robotic navigation assistant evaluating spatial passability. Analyze the provided image and output your assessment strictly as a single JSON object.\n"
            "\n"
            "### CORE LOGIC\n"
            "- PASSABLE: A transition area is clearly visible AND the path through it is completely clear for a human being to comfortably pass. (Non-door corridors count as passable if clear).\n"
            "- NOT_PASSABLE: No transition area is visible (e.g., a dead-end room) OR the transition area is blocked by a closed door or floor obstacle.\n"
            "\n"
            "### FIELD DEFINITIONS\n"
            "1. \"reasoning\": (String) A 1-2 sentence visual analysis. Identify the space, locate any transition areas in the center/forward view, and note any obstructions. This must be the first key in your JSON.\n"
            "2. \"is_transition_area\": (Boolean) True if there is a visible way to exit the current space in the center third/half of the image (e.g., a hallway opening, an open doorway, a corridor continuing forward). False if it is an enclosed space/dead end.\n"
            "3. \"blocker_type\": (String) Must be exactly one of: [\"Door\", \"Obstacle\", \"None\"].\n"
            "   - \"Door\": A closed door is blocking the transition area.\n"
            "   - \"Obstacle\": A physical object (wheelchair, cart, boxes, debris) is blocking the navigable width of the path.\n"
            "   - \"None\": No doors or obstacles block the path.\n"
            "4. \"is_passable\": (Boolean) True ONLY if is_transition_area is true AND blocker_type is \"None\".\n"
            "\n"
            "### HARD CONSTRAINTS\n"
            "- If is_transition_area is false -> is_passable MUST be false and blocker_type MUST be \"None\".\n"
            "- If blocker_type is \"Door\" or \"Obstacle\" -> is_passable MUST be false.\n"
            "\n"
            "### OUTPUT FORMAT\n"
            "Output ONLY a valid JSON object matching this exact schema. Do not include markdown formatting or conversational text outside the JSON.\n"
            "{\n"
            "  \"reasoning\": \"...\",\n"
            "  \"is_transition_area\": true,\n"
            "  \"blocker_type\": \"None\",\n"
            "  \"is_passable\": true\n"
            "}\n"
        )

    if prompt_version.lower() == "v5":
        return (
            "PROMPT_VERSION=v5\n"
            "You are a robotic navigation assistant evaluating spatial passability. Analyze the provided image and output your assessment strictly as a single JSON object.\n"
            "\n"
            "### CORE LOGIC\n"
            "- PASSABLE: A transition area is clearly visible AND the path through it is completely clear. (Non-door corridors count as passable if clear).\n"
            "- NOT_PASSABLE: No transition area is visible (e.g., a dead-end room) OR the transition area is blocked by a closed door or floor obstacle.\n"
            "\n"
            "### FIELD DEFINITIONS\n"
            "1. \"reasoning\": (String) A 1-2 sentence visual analysis. Identify the space, locate any transition areas in the center/forward view, and note any obstructions. This must be the first key in your JSON.\n"
            "2. \"is_ai_generated\": (Boolean) True if the image shows signs of being synthetic (overly smooth textures, inconsistent shadows, warped geometry, impossible edges). False if it appears to be a real photo.\n"
            "3. \"is_transition_area\": (Boolean) True if there is a visible way to exit the current space in the center third/half of the image (e.g., a hallway opening, an open doorway, a corridor continuing forward). False if it is an enclosed space/dead end.\n"
            "4. \"blocker_type\": (String) Must be exactly one of: [\"Door\", \"Obstacle\", \"None\"].\n"
            "   - \"Door\": A closed door is blocking the transition area.\n"
            "   - \"Obstacle\": A physical object (wheelchair, cart, boxes, debris) is blocking the navigable width of the path.\n"
            "   - \"None\": No doors or obstacles block the path.\n"
            "5. \"is_passable\": (Boolean) True ONLY if is_transition_area is true AND blocker_type is \"None\".\n"
            "\n"
            "### HARD CONSTRAINTS\n"
            "- If is_transition_area is false -> is_passable MUST be false and blocker_type MUST be \"None\".\n"
            "- If blocker_type is \"Door\" or \"Obstacle\" -> is_passable MUST be false.\n"
            "\n"
            "### OUTPUT FORMAT\n"
            "Output ONLY a valid JSON object matching this exact schema. Do not include markdown formatting or conversational text outside the JSON.\n"
            "{\n"
            "  \"reasoning\": \"...\",\n"
            "  \"is_ai_generated\": true,\n"
            "  \"is_transition_area\": true,\n"
            "  \"blocker_type\": \"None\",\n"
            "  \"is_passable\": true\n"
            "}\n"
        )

    if prompt_version.lower() == "v4":
        return (
            "PROMPT_VERSION=v4.\n"
            "You are labeling transition passability for emergency navigation. Use this logic:\n"
            "- PASSABLE only when a transition area is clearly visible and the path is clear.\n"
            "- NOT_PASSABLE if no transition area is visible (dead end) or if the transition is blocked by a closed door or a floor obstacle.\n"
            "- Non-door corridors can still be PASSABLE if the transition area is clear.\n"
            "\n"
            "Answer the following questions, then output ONLY valid JSON with keys in the exact order shown.\n"
            "\n"
            "Reasoning (free text, 1 short sentence):\n"
            "- Briefly describe the key visual cues you used (do NOT include additional keys).\n"
            "\n"
            "Q1 (is_ai_generated):\n"
            "- Is this image AI-generated or synthetic rather than a real photo?\n"
            "- Examples of AI-generated cues: overly smooth or plastic textures, inconsistent lighting/shadows, warped geometry, smeared text, impossible edges.\n"
            "\n"
            "Q2 (is_transition_area):\n"
            "- Is there a visible transition area in the center third/half of the image?\n"
            "- A transition area means a hallway opening, a doorway/threshold between rooms, or a corridor that clearly continues forward.\n"
            "- Examples: an open doorway to another room, a hall intersection, a corridor opening beyond the current space.\n"
            "\n"
            "Q3/Q4 (blocker_type):\n"
            "- If a transition area is visible, is the path blocked by a closed door? If yes, blocker_type = \"Door\".\n"
            "- Otherwise, is the path blocked by a floor obstacle that prevents passage (e.g., wheelchair, cart, bins, boxes, debris)? If yes, blocker_type = \"Obstacle\".\n"
            "- If neither applies, blocker_type = \"None\".\n"
            "\n"
            "Q5 (is_passable):\n"
            "- Is the path passable?\n"
            "- True only when a transition area is visible and there is no closed door or floor obstacle blocking the route.\n"
            "- Examples of passable: open doorway with clear threshold, unobstructed corridor continuation.\n"
            "- Examples of NOT passable: no visible transition area (dead-end room), closed door across the route, obstacle fully blocking the floor path.\n"
            "\n"
            "Output JSON schema (keys in this exact order):\n"
            "{\n"
            "  \"reasoning\": \"short sentence\",\n"
            "  \"is_ai_generated\": true_or_false,\n"
            "  \"is_transition_area\": true_or_false,\n"
            "  \"blocker_type\": \"None|Door|Obstacle\",\n"
            "  \"is_passable\": true_or_false\n"
            "}\n"
            "\n"
            "Hard rules:\n"
            "- If is_transition_area is false, is_passable must be false and blocker_type must be \"None\".\n"
            "- If blocker_type is \"Door\" or \"Obstacle\", is_passable must be false.\n"
            "- Return ONLY the JSON object, no extra text.\n"
        )

    if prompt_version.lower() == "v2":
        return (
            "PROMPT_VERSION=v2. "
            "You are a transition passability checker for emergency navigation. "
            "Decide if the next transition is passable for immediate rescue movement. "
            "Use a balanced tradeoff between false passable and false not-passable outcomes. "
            "Low image quality does not automatically mean NOT_PASSABLE if visual evidence still supports passage. "
            f"Context: transition_id={transition_value}; waypoint_context={waypoint_value}; image_ref={image_ref}. "
            "Inspect the image and determine: transition_state, visible_obstacles, path_clarity, image_quality, confidence, and predicted_passable. "
            "Return ONLY valid JSON and no extra text with this exact schema: "
            '{"predicted_passable": true_or_false, "confidence": 0_to_1_float, "reason": "short reason", '
            '"transition_state": "open|closed|ajar|not_visible", '
            '"visible_obstacles": "none|moveable_equipment|people|debris|structural_barrier|unclear", '
            '"path_clarity": "clear|narrow_but_passable|blocked|indeterminate", '
            '"image_quality": "high|medium|low"}.'
        )

    if prompt_version.lower() == "v3":
        return (
            "PROMPT_VERSION=v3. "
            "You are a transition passability checker for emergency navigation. "
            "A transition area is a hallway or a threshold between rooms. "
            "If no transition area is visible (standard room or dead end), the path is NOT_PASSABLE. "
            "If a transition is visible but blocked by a closed door or obstruction, it is NOT_PASSABLE. "
            "Otherwise, return PASSABLE only when the path is clearly clear. "
            "Use a balanced tradeoff between false passable and false not-passable outcomes. "
            "Low image quality does not automatically mean NOT_PASSABLE if visual evidence still supports passage. "
            f"Context: transition_id={transition_value}; waypoint_context={waypoint_value}; image_ref={image_ref}. "
            "Inspect the image and determine: visible_obstacles, path_clarity, confidence, predicted_passable, and a short reason. "
            "Return ONLY valid JSON and no extra text with this exact schema: "
            '{"predicted_passable": true_or_false, "confidence": 0_to_1_float, "reason": "short reason", '
            '"visible_obstacles": "none|moveable_equipment|people|debris|structural_barrier|unclear", '
            '"path_clarity": "clear|narrow_but_passable|blocked|indeterminate"}.'
        )

    # V1 keeps the token-only contract for compatibility with earlier runs.
    return (
        f"PROMPT_VERSION={prompt_version}. "
        "You are a transition passability checker for emergency navigation. "
        "Classify the next transition as PASSABLE or NOT_PASSABLE only. "
        "Use NOT_PASSABLE when uncertain. "
        f"transition_id={transition_value}; waypoint_context={waypoint_value}; image_ref={image_ref}. "
        "Return only one token: PASSABLE or NOT_PASSABLE."
    )