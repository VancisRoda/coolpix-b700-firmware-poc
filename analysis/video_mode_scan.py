"""List B700 V1.6 image-mode table entries from a local official main.payload.

These tables are used by width/height selectors in the recorder setup path.
An entry's presence does not prove that it can be selected or recorded.

Run: python analysis/video_mode_scan.py --main build/main.payload
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path


MAIN_SHA256 = "3f1481123333d0e442bd5371d335b5983d6028d3c0f5f50c6e54d53c37c26da7"
MAIN_BASE = 0x000C0000
MODE_COUNT = 34
DESCRIPTOR_BASE = 0x00C87B18
CONFIG_CATEGORY_BASE = 0x00C879EC
TABLES = {
    "aux_a": 0x00C89F1C,
    "aux_b": 0x00C89FA4,
    "width": 0x00C89E0C,
    "height": 0x00C89E94,
}


def scan(image: bytes) -> list[dict[str, int | list[int]]]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Input is not the decoded official B700 V1.6 main.payload")
    rows = []
    for mode_id in range(MODE_COUNT):
        row = {"mode_id": mode_id}
        for name, address in TABLES.items():
            row[name] = struct.unpack_from("<I", image, address - MAIN_BASE + mode_id * 4)[0]
        descriptor_offset = DESCRIPTOR_BASE - MAIN_BASE + mode_id * 12
        row["descriptor_bytes"] = list(image[descriptor_offset:descriptor_offset + 12])
        row["config_category"] = image[CONFIG_CATEGORY_BASE - MAIN_BASE + mode_id]
        rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", required=True, type=Path, help="locally decoded official V1.6 main.payload")
    args = parser.parse_args()
    rows = scan(args.main.read_bytes())
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
