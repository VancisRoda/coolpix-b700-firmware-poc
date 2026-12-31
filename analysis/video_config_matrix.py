"""Read static capture-configuration rows for B700 V1.6 mode categories.

The row index in ARM routine 0x004f6a70 is category + 10 * runtime_index.
Modes with descriptor flag 0 or 3 may instead use a runtime override when
the routine receives a non-null context. This reports the official static
words, not the actual configuration of a recorded movie. The register meanings
and runtime index used during a particular movie are not established.

Run: python analysis/video_config_matrix.py --main build/main.payload
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path

from video_mode_scan import MAIN_BASE, scan


LITERAL_COLUMNS_0 = tuple(range(0x004F7224, 0x004F7244, 4))
LITERAL_COLUMNS_1 = tuple(range(0x004F7244, 0x004F7264, 4))
SELECTED = (1, 5, 6, 13, 14, 23, 24, 32)


def u32(image: bytes, address: int) -> int:
    return struct.unpack_from("<I", image, address - MAIN_BASE)[0]


def config_rows(image: bytes, runtime_index: int) -> list[dict]:
    if not 0 <= runtime_index <= 6:
        raise ValueError("runtime_index must be 0 through 6")
    modes = scan(image)  # SHA-256 gate for the exact official V1.6 image.
    columns = [tuple(u32(image, a) for a in literals)
               for literals in (LITERAL_COLUMNS_0, LITERAL_COLUMNS_1)]
    if columns[0][0] != 0x00C8A02C or columns[1][0] != 0x00C8A8EC:
        raise ValueError("Unexpected capture-configuration table pointers")
    result = []
    for mode_id in SELECTED:
        mode = modes[mode_id]
        category = mode["config_category"]
        flags = {str(position): mode["descriptor_bytes"][position]
                 for position in (0, 1, 3)}
        row = category + 10 * runtime_index
        words = [[u32(image, column + 4 * row) for column in side]
                 for side in columns]
        result.append({"mode_id": mode_id, "geometry": [mode["width"], mode["height"]],
                       "category": category, "runtime_index": runtime_index,
                       "row_index": row, "override_descriptor_flags": flags,
                       "runtime_override_possible": bool(flags["0"] or flags["3"]),
                       "phase_0_words": words[0],
                       "phase_1_words": words[1]})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--runtime-index", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps({"scope": "official static data tables; runtime overrides, index and field meanings unverified",
                      "rows": config_rows(args.main.read_bytes(), args.runtime_index)}, indent=2))


if __name__ == "__main__":
    main()
