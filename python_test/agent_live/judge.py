"""Independent acceptance of serialized Qt objects against a frozen task."""

import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def judge(task, initial, final, tool_calls):
    nodes = {n["name"]: n["component_name"] for n in final["nodes"]}
    edges = [tuple(e) for e in final["edges"]]
    expected = [tuple(e) for e in task["edges"]]
    existing = {n["name"]: n for n in initial["nodes"]}
    current = {n["name"]: n for n in final["nodes"]}
    boxes = [n["scene_rect"] for n in final["nodes"]]
    overlaps = []
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[i+1:], i+1):
            if min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1]):
                overlaps.append([final["nodes"][i]["name"], final["nodes"][j]["name"]])
    layouts = [call["result"] for call in tool_calls if call["tool"] == "auto_layout"]
    checks = {
        "exact_node_set": nodes == task["nodes"],
        "exact_edges_and_no_extra_edges": sorted(edges) == sorted(expected),
        "single_driver": len({(e[2], e[3]) for e in edges}) == len(edges),
        "existing_parameters_preserved": all(name in current and n["params"] == current[name]["params"] for name, n in existing.items()),
        "node_rectangles_do_not_overlap": not overlaps,
        "layout_call_succeeded": bool(layouts) and layouts[-1].get("success") is True,
        "device_stayed_disconnected": not initial["serial_open"] and not final["serial_open"],
    }
    return {"canvas_correct": all(checks.values()),
            "topology_correct": all(v for k, v in checks.items() if k != "layout_call_succeeded"), "checks": checks,
            "node_overlaps": overlaps, "expected_topology_hash": digest({"nodes": task["nodes"], "edges": sorted(expected)})}
