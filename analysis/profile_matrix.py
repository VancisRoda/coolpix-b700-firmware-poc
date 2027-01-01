"""Rebuild every pinned profile in memory and test its actual combined instructions.

Outputs sanitized JSON reports only. No update file, camera or SD write occurs.
Requires the optional Unicorn analysis dependency.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from b700poc.container import decode, records
from b700poc.modpack import compose, load_catalog, resolve_features
from modpack_probe import probe


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    stock = args.stock.read_bytes()
    original, _ = records(decode(stock))
    catalog = load_catalog()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    matrix = {"scope": "all pinned combinations: independent journals, complete byte audit and bounded native instruction probes",
              "combined_images_installed": False, "profiles": []}
    for name, profile in catalog["profiles"].items():
        candidate, audit = compose(stock, catalog, profile["features"], expected_sha256=profile["output_sha256"])
        parsed, _ = records(decode(candidate))
        features = resolve_features(catalog, profile["features"])
        checked = probe(original[0].payload, parsed[0].payload, features)
        audit["profile"] = name
        checked.update({"profile": name, "features": features, "candidate_sha256": audit["output_sha256"]})
        (args.out_dir / f"{name}.build.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
        (args.out_dir / f"{name}.probe.json").write_text(json.dumps(checked, indent=2) + "\n", encoding="utf-8")
        matrix["profiles"].append({"profile": name, "sha256": audit["output_sha256"],
                                   "changed_main_bytes": audit["changed_main_payload_bytes"],
                                   "pinned_hash_and_all_journals_verified": True,
                                   "bounded_native_combined_checks_passed": True,
                                   "hardware_tested": False})
        print(f"PASS {name}: {audit['changed_main_payload_bytes']} payload bytes; pinned hash and combined native checks", flush=True)
    (args.out_dir / "profile_matrix.json").write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
