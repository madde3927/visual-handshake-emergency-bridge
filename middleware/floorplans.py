"""
Two realistic simulated healthcare floor-plan graphs for rescue-route orchestration.

They are compatible with the structure in your current topology service:
    node -> {
        "connections": [...],
        "door_entity": "lock...." or None,
        "light_entity": "light...." or None,
    }

Important modeling convention:
- A node's door_entity is treated as the door required when entering that node.
- Corridor nodes often have no door_entity.
- Patient/resident/private/support rooms usually have door_entity.
- Some ward/household/courtyard/fire-link nodes have door_entity to simulate security/fire doors.
"""


HOSPITAL_RESCUE_GRAPH = {
    # Public / arrival zone
    "main_entrance": {
        "connections": ["main_lobby"],
        "door_entity": "lock.hospital_main_sliding_doors",
        "light_entity": "light.main_entrance",
    },
    "main_lobby": {
        "connections": ["main_entrance", "reception", "central_hall", "public_waiting"],
        "door_entity": None,
        "light_entity": "light.main_lobby",
    },
    "reception": {
        "connections": ["main_lobby", "central_hall"],
        "door_entity": None,
        "light_entity": "light.reception",
    },
    "public_waiting": {
        "connections": ["main_lobby", "triage_corridor"],
        "door_entity": None,
        "light_entity": "light.public_waiting",
    },

    # Emergency / ambulance access
    "ambulance_bay": {
        "connections": ["ed_airlock"],
        "door_entity": None,
        "light_entity": "light.ambulance_bay",
    },
    "ed_airlock": {
        "connections": ["ambulance_bay", "triage_corridor"],
        "door_entity": "lock.ed_airlock_doors",
        "light_entity": "light.ed_airlock",
    },
    "triage_corridor": {
        "connections": ["public_waiting", "ed_airlock", "exam_corridor", "imaging_corridor"],
        "door_entity": None,
        "light_entity": "light.triage_corridor",
    },
    "exam_corridor": {
        "connections": ["triage_corridor", "exam_room_1", "exam_room_2", "resuscitation_bay", "central_hall"],
        "door_entity": None,
        "light_entity": "light.exam_corridor",
    },
    "exam_room_1": {
        "connections": ["exam_corridor"],
        "door_entity": "lock.exam_room_1_door",
        "light_entity": "light.exam_room_1",
    },
    "exam_room_2": {
        "connections": ["exam_corridor"],
        "door_entity": "lock.exam_room_2_door",
        "light_entity": "light.exam_room_2",
    },
    "resuscitation_bay": {
        "connections": ["exam_corridor"],
        "door_entity": "lock.resuscitation_bay_door",
        "light_entity": "light.resuscitation_bay",
    },

    # Diagnostic / service loop
    "imaging_corridor": {
        "connections": ["triage_corridor", "xray_room", "ct_room", "central_hall", "service_corridor"],
        "door_entity": None,
        "light_entity": "light.imaging_corridor",
    },
    "xray_room": {
        "connections": ["imaging_corridor"],
        "door_entity": "lock.xray_room_door",
        "light_entity": "light.xray_room",
    },
    "ct_room": {
        "connections": ["imaging_corridor"],
        "door_entity": "lock.ct_room_door",
        "light_entity": "light.ct_room",
    },
    "service_corridor": {
        "connections": ["imaging_corridor", "clean_utility", "dirty_utility", "staff_corridor", "east_fire_exit"],
        "door_entity": "lock.service_corridor_access_door",
        "light_entity": "light.service_corridor",
    },
    "clean_utility": {
        "connections": ["service_corridor"],
        "door_entity": "lock.clean_utility_door",
        "light_entity": "light.clean_utility",
    },
    "dirty_utility": {
        "connections": ["service_corridor"],
        "door_entity": "lock.dirty_utility_door",
        "light_entity": "light.dirty_utility",
    },

    # Staff access
    "staff_entrance": {
        "connections": ["staff_lockers"],
        "door_entity": "lock.staff_entrance_door",
        "light_entity": "light.staff_entrance",
    },
    "staff_lockers": {
        "connections": ["staff_entrance", "staff_corridor"],
        "door_entity": "lock.staff_lockers_door",
        "light_entity": "light.staff_lockers",
    },
    "staff_corridor": {
        "connections": ["staff_lockers", "staff_room", "medication_room", "central_hall", "service_corridor"],
        "door_entity": None,
        "light_entity": "light.staff_corridor",
    },
    "staff_room": {
        "connections": ["staff_corridor"],
        "door_entity": "lock.staff_room_door",
        "light_entity": "light.staff_room",
    },
    "medication_room": {
        "connections": ["staff_corridor"],
        "door_entity": "lock.medication_room_door",
        "light_entity": "light.medication_room",
    },

    # Main ward core
    "central_hall": {
        "connections": [
            "main_lobby", "reception", "exam_corridor", "imaging_corridor",
            "staff_corridor", "nurse_station", "north_ward_corridor",
            "south_ward_corridor", "west_fire_exit"
        ],
        "door_entity": None,
        "light_entity": "light.central_hall",
    },
    "nurse_station": {
        "connections": ["central_hall"],
        "door_entity": None,
        "light_entity": "light.nurse_station",
    },
    "north_ward_corridor": {
        "connections": [
            "central_hall", "patient_room_101", "patient_room_102",
            "patient_room_103", "patient_room_104", "ward_loop_bridge"
        ],
        "door_entity": "lock.north_ward_security_door",
        "light_entity": "light.north_ward_corridor",
    },
    "south_ward_corridor": {
        "connections": [
            "central_hall", "patient_room_105", "patient_room_106",
            "patient_room_107", "patient_room_108", "ward_loop_bridge"
        ],
        "door_entity": "lock.south_ward_security_door",
        "light_entity": "light.south_ward_corridor",
    },
    "ward_loop_bridge": {
        "connections": ["north_ward_corridor", "south_ward_corridor", "east_fire_exit"],
        "door_entity": "lock.ward_loop_fire_door",
        "light_entity": "light.ward_loop_bridge",
    },
    "patient_room_101": {
        "connections": ["north_ward_corridor"],
        "door_entity": "lock.patient_room_101_door",
        "light_entity": "light.patient_room_101",
    },
    "patient_room_102": {
        "connections": ["north_ward_corridor"],
        "door_entity": "lock.patient_room_102_door",
        "light_entity": "light.patient_room_102",
    },
    "patient_room_103": {
        "connections": ["north_ward_corridor"],
        "door_entity": "lock.patient_room_103_door",
        "light_entity": "light.patient_room_103",
    },
    "patient_room_104": {
        "connections": ["north_ward_corridor"],
        "door_entity": "lock.patient_room_104_door",
        "light_entity": "light.patient_room_104",
    },
    "patient_room_105": {
        "connections": ["south_ward_corridor"],
        "door_entity": "lock.patient_room_105_door",
        "light_entity": "light.patient_room_105",
    },
    "patient_room_106": {
        "connections": ["south_ward_corridor"],
        "door_entity": "lock.patient_room_106_door",
        "light_entity": "light.patient_room_106",
    },
    "patient_room_107": {
        "connections": ["south_ward_corridor"],
        "door_entity": "lock.patient_room_107_door",
        "light_entity": "light.patient_room_107",
    },
    "patient_room_108": {
        "connections": ["south_ward_corridor"],
        "door_entity": "lock.patient_room_108_door",
        "light_entity": "light.patient_room_108",
    },

    # Fire exits / vertical evacuation
    "west_fire_exit": {
        "connections": ["central_hall"],
        "door_entity": "lock.west_fire_exit_door",
        "light_entity": "light.west_fire_exit",
    },
    "east_fire_exit": {
        "connections": ["ward_loop_bridge", "service_corridor"],
        "door_entity": "lock.east_fire_exit_door",
        "light_entity": "light.east_fire_exit",
    },
}


NURSING_HOME_RESCUE_GRAPH = {
    # Public entrance / admin
    "main_entrance": {
        "connections": ["vestibule"],
        "door_entity": "lock.nh_main_entrance_door",
        "light_entity": "light.nh_main_entrance",
    },
    "vestibule": {
        "connections": ["main_entrance", "reception"],
        "door_entity": "lock.nh_inner_vestibule_door",
        "light_entity": "light.nh_vestibule",
    },
    "reception": {
        "connections": ["vestibule", "central_living_area", "admin_office"],
        "door_entity": None,
        "light_entity": "light.nh_reception",
    },
    "admin_office": {
        "connections": ["reception"],
        "door_entity": "lock.admin_office_door",
        "light_entity": "light.admin_office",
    },
    "central_living_area": {
        "connections": [
            "reception", "staff_base", "dining_room", "therapy_room",
            "north_household_entry", "south_household_entry", "courtyard_hall"
        ],
        "door_entity": None,
        "light_entity": "light.central_living_area",
    },
    "staff_base": {
        "connections": ["central_living_area", "med_cart_room", "staff_room"],
        "door_entity": None,
        "light_entity": "light.staff_base",
    },
    "staff_room": {
        "connections": ["staff_base", "service_corridor"],
        "door_entity": "lock.nh_staff_room_door",
        "light_entity": "light.nh_staff_room",
    },
    "med_cart_room": {
        "connections": ["staff_base"],
        "door_entity": "lock.med_cart_room_door",
        "light_entity": "light.med_cart_room",
    },
    "therapy_room": {
        "connections": ["central_living_area"],
        "door_entity": "lock.therapy_room_door",
        "light_entity": "light.therapy_room",
    },
    "dining_room": {
        "connections": ["central_living_area", "kitchen"],
        "door_entity": None,
        "light_entity": "light.dining_room",
    },

    # Service / back-of-house route
    "service_entrance": {
        "connections": ["service_corridor"],
        "door_entity": "lock.service_entrance_door",
        "light_entity": "light.service_entrance",
    },
    "service_corridor": {
        "connections": ["service_entrance", "kitchen", "laundry", "staff_room", "south_corridor_back_link"],
        "door_entity": None,
        "light_entity": "light.service_corridor",
    },
    "kitchen": {
        "connections": ["service_corridor", "dining_room"],
        "door_entity": "lock.kitchen_door",
        "light_entity": "light.kitchen",
    },
    "laundry": {
        "connections": ["service_corridor"],
        "door_entity": "lock.laundry_door",
        "light_entity": "light.laundry",
    },

    # North household / residential wing
    "north_household_entry": {
        "connections": ["central_living_area", "north_lounge"],
        "door_entity": "lock.north_household_security_door",
        "light_entity": "light.north_household_entry",
    },
    "north_lounge": {
        "connections": ["north_household_entry", "north_corridor_front", "courtyard_hall"],
        "door_entity": None,
        "light_entity": "light.north_lounge",
    },
    "north_corridor_front": {
        "connections": [
            "north_lounge", "resident_room_201", "resident_room_202",
            "assisted_bath_north", "north_corridor_back"
        ],
        "door_entity": None,
        "light_entity": "light.north_corridor_front",
    },
    "north_corridor_back": {
        "connections": [
            "north_corridor_front", "resident_room_203", "resident_room_204",
            "resident_room_205", "north_fire_exit", "courtyard_hall"
        ],
        "door_entity": None,
        "light_entity": "light.north_corridor_back",
    },
    "assisted_bath_north": {
        "connections": ["north_corridor_front"],
        "door_entity": "lock.assisted_bath_north_door",
        "light_entity": "light.assisted_bath_north",
    },
    "resident_room_201": {
        "connections": ["north_corridor_front"],
        "door_entity": "lock.resident_room_201_door",
        "light_entity": "light.resident_room_201",
    },
    "resident_room_202": {
        "connections": ["north_corridor_front"],
        "door_entity": "lock.resident_room_202_door",
        "light_entity": "light.resident_room_202",
    },
    "resident_room_203": {
        "connections": ["north_corridor_back"],
        "door_entity": "lock.resident_room_203_door",
        "light_entity": "light.resident_room_203",
    },
    "resident_room_204": {
        "connections": ["north_corridor_back"],
        "door_entity": "lock.resident_room_204_door",
        "light_entity": "light.resident_room_204",
    },
    "resident_room_205": {
        "connections": ["north_corridor_back"],
        "door_entity": "lock.resident_room_205_door",
        "light_entity": "light.resident_room_205",
    },

    # South household / residential wing
    "south_household_entry": {
        "connections": ["central_living_area", "south_lounge"],
        "door_entity": "lock.south_household_security_door",
        "light_entity": "light.south_household_entry",
    },
    "south_lounge": {
        "connections": ["south_household_entry", "south_corridor_front", "courtyard_hall"],
        "door_entity": None,
        "light_entity": "light.south_lounge",
    },
    "south_corridor_front": {
        "connections": [
            "south_lounge", "resident_room_206", "resident_room_207",
            "assisted_bath_south", "south_corridor_back"
        ],
        "door_entity": None,
        "light_entity": "light.south_corridor_front",
    },
    "south_corridor_back": {
        "connections": [
            "south_corridor_front", "resident_room_208", "resident_room_209",
            "resident_room_210", "south_fire_exit", "south_corridor_back_link", "courtyard_hall"
        ],
        "door_entity": None,
        "light_entity": "light.south_corridor_back",
    },
    "south_corridor_back_link": {
        "connections": ["south_corridor_back", "service_corridor"],
        "door_entity": "lock.south_service_fire_door",
        "light_entity": "light.south_corridor_back_link",
    },
    "assisted_bath_south": {
        "connections": ["south_corridor_front"],
        "door_entity": "lock.assisted_bath_south_door",
        "light_entity": "light.assisted_bath_south",
    },
    "resident_room_206": {
        "connections": ["south_corridor_front"],
        "door_entity": "lock.resident_room_206_door",
        "light_entity": "light.resident_room_206",
    },
    "resident_room_207": {
        "connections": ["south_corridor_front"],
        "door_entity": "lock.resident_room_207_door",
        "light_entity": "light.resident_room_207",
    },
    "resident_room_208": {
        "connections": ["south_corridor_back"],
        "door_entity": "lock.resident_room_208_door",
        "light_entity": "light.resident_room_208",
    },
    "resident_room_209": {
        "connections": ["south_corridor_back"],
        "door_entity": "lock.resident_room_209_door",
        "light_entity": "light.resident_room_209",
    },
    "resident_room_210": {
        "connections": ["south_corridor_back"],
        "door_entity": "lock.resident_room_210_door",
        "light_entity": "light.resident_room_210",
    },

    # Courtyard / alternate loop
    "courtyard_hall": {
        "connections": [
            "central_living_area", "north_lounge", "north_corridor_back",
            "south_lounge", "south_corridor_back", "secured_courtyard"
        ],
        "door_entity": "lock.courtyard_hall_fire_door",
        "light_entity": "light.courtyard_hall",
    },
    "secured_courtyard": {
        "connections": ["courtyard_hall"],
        "door_entity": "lock.secured_courtyard_door",
        "light_entity": "light.secured_courtyard",
    },

    # Emergency exits
    "north_fire_exit": {
        "connections": ["north_corridor_back"],
        "door_entity": "lock.north_fire_exit_door",
        "light_entity": "light.north_fire_exit",
    },
    "south_fire_exit": {
        "connections": ["south_corridor_back"],
        "door_entity": "lock.south_fire_exit_door",
        "light_entity": "light.south_fire_exit",
    },
}


def validate_graph(graph: dict) -> dict:
    """Small helper for simulation tests. Checks missing and non-bidirectional links."""
    missing_nodes = []
    non_bidirectional_links = []

    for node, data in graph.items():
        for neighbor in data.get("connections", []):
            if neighbor not in graph:
                missing_nodes.append({"node": node, "missing_neighbor": neighbor})
            elif node not in graph[neighbor].get("connections", []):
                non_bidirectional_links.append({"from": node, "to": neighbor})

    return {
        "node_count": len(graph),
        "missing_nodes": missing_nodes,
        "non_bidirectional_links": non_bidirectional_links,
        "valid": not missing_nodes and not non_bidirectional_links,
    }


if __name__ == "__main__":
    for graph_name, graph in {
        "hospital": HOSPITAL_RESCUE_GRAPH,
        "nursing_home": NURSING_HOME_RESCUE_GRAPH,
    }.items():
        print(graph_name, validate_graph(graph))
