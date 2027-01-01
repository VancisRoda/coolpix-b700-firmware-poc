"""Index Ghidra function hypotheses and reviewed B700 roles without code export.

Generate --inventory with ghidra/B700Inventory.java on your local project.
The supplied snapshot is explicitly partial. It does not interpret every function.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path

from video_mode_scan import MAIN_BASE, MAIN_SHA256


ANNOTATIONS = Path(__file__).with_name("function_annotations.json")
ROLE_MAPS = (("exposure_function_map_lab.json", "entries", "main_sha256", "exposure"),
             ("video_semantic_atlas_lab.json", "entries", "main_sha256", "video"),
             ("menu_mods_function_map.json", "functions", "source_main_sha256", "menu"))


def reviewed_annotations() -> dict:
    """Join the maintained domain maps; every map must identify exact stock.

    A role can describe a slice or data entry rather than a function boundary.
    Those addresses remain explicit in the summary when Ghidra has no entry.
    """
    root = Path(__file__).resolve().parents[1]
    roles = {}
    sources = []
    for filename, entries_key, hash_key, domain in ROLE_MAPS:
        path = root / "evidence" / filename
        raw = path.read_bytes()
        source = json.loads(raw)
        if source.get(hash_key) != MAIN_SHA256:
            raise ValueError(f"Reviewed map does not identify the official main payload: {filename}")
        for item in source[entries_key]:
            address = int(item["address"], 0)
            role = item.get("role") or item.get("detail") or item.get("name")
            if not role:
                raise ValueError(f"Reviewed map entry has no role: {filename}")
            roles[address] = {"address": hex(address), "role": role, "domain": domain,
                              "evidence": "evidence/" + filename}
        sources.append({"file": "evidence/" + filename, "sha256": hashlib.sha256(raw).hexdigest()})
    # Manual cross-domain corrections take precedence over older map wording.
    raw = ANNOTATIONS.read_bytes()
    for item in json.loads(raw)["functions"]:
        roles[int(item["address"], 0)] = item
    sources.append({"file": "analysis/function_annotations.json", "sha256": hashlib.sha256(raw).hexdigest()})
    return {"functions": [roles[address] for address in sorted(roles)], "sources": sources}


def atlas(image: bytes, inventory: dict, annotations: dict, *, analysis_completed: bool = False,
          timeout_seconds: int | None = None, analyzer_seconds: int | None = None) -> tuple[list[dict], dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official B700 V1.6 main.payload")
    roles = {int(item["address"], 0): item for item in annotations["functions"]}
    functions = inventory["functions"]
    if inventory["function_count"] != len(functions):
        raise ValueError("Inventory count does not match its records")
    seen: set[int] = set()
    result = []
    for item in functions:
        address = int(item["address"], 16)
        if address in seen or not MAIN_BASE <= address < MAIN_BASE + len(image):
            raise ValueError("Duplicate or out-of-image function entry")
        seen.add(address)
        end = int(item["end"], 16)
        size = item["body_bytes"]
        questionable = (end < address or end >= MAIN_BASE + len(image) or size > 65536)
        annotation = roles.get(address)
        result.append({"address": f"0x{address:08x}",
                       "analysis_name": item["name"], "body_bytes": size,
                       "domain": annotation["domain"] if annotation else "unreviewed",
                       "reviewed_role": annotation["role"] if annotation else "",
                       "role_evidence": annotation["evidence"] if annotation else "",
                       "boundary_questionable": questionable,
                       "callees": ";".join("0x" + a for a in item["callees"])})
    missing = [item for address, item in roles.items() if address not in seen]
    counts = collections.Counter(item["domain"] for item in result)
    summary = {"scope": "Partial automatic function-boundary and call metadata, with a small reviewed role map",
               "official_main_sha256": MAIN_SHA256,
               "automatic_analysis_completed": analysis_completed,
               "configured_analysis_timeout_seconds": timeout_seconds,
               "reported_analyzer_seconds": analyzer_seconds,
               "snapshot_limit": "Automatic boundaries and calls remain hypotheses; see the local Ghidra log for analysis completion and errors.",
               "function_boundary_hypotheses": len(result),
               "reviewed_entry_roles_in_snapshot": len(result) - counts["unreviewed"],
               "reviewed_slices_or_entries_not_in_snapshot": missing,
               "reviewed_annotation_sources": annotations.get("sources", []),
               "domain_counts": dict(sorted(counts.items())),
               "questionable_boundary_count": sum(row["boundary_questionable"] for row in result),
               "complete_semantic_interpretation": False,
               "indirect_calls_and_unclassified_regions_resolved": False}
    return result, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--index-csv", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--analysis-completed", action="store_true", help="Set only if the Ghidra log proves completion")
    parser.add_argument("--analysis-timeout-seconds", type=int)
    parser.add_argument("--reported-analyzer-seconds", type=int)
    args = parser.parse_args()
    rows, summary = atlas(args.main.read_bytes(), json.loads(args.inventory.read_text(encoding="utf-8")),
                          reviewed_annotations(),
                          analysis_completed=args.analysis_completed,
                          timeout_seconds=args.analysis_timeout_seconds,
                          analyzer_seconds=args.reported_analyzer_seconds)
    args.index_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.index_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
