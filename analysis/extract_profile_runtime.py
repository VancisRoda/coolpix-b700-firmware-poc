"""Privately extract the actual bytes of a pinned built profile for native probes.

Only an explicitly selected new directory receives Nikon-owned payloads. These
files are local analysis inputs and must not be published with the source code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b700poc.container import decode, records
from b700poc.modpack import load_catalog
from runtime_gui_probe import expand_built_main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--extract-dir", type=Path, required=True)
    args = parser.parse_args()
    catalog = load_catalog()
    profile = catalog["profiles"].get(args.profile)
    if profile is None:
        parser.error("Unknown pinned profile")
    image = args.candidate.resolve(strict=True).read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    if digest != profile["output_sha256"]:
        raise ValueError("Candidate does not match the selected pinned profile")
    parsed, _ = records(decode(image))
    main_payload = parsed[0].payload
    expanded = expand_built_main(main_payload, data_append_bytes=profile.get("runtime_extensions", {}).get("data", 0))
    output = args.extract_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = {}
    for name, payload in {"main": main_payload, **expanded}.items():
        with (output / (name + ".payload")).open("xb") as stream:
            stream.write(payload)
        result[name] = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    print(json.dumps({"profile": args.profile, "candidate_sha256": digest,
                      "private_payloads_written": result, "camera_accessed": False}, indent=2))


if __name__ == "__main__":
    main()
