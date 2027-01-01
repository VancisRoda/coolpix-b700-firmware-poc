"""Catalog plausible native menu descriptors in official B700 V1.6.

The table shape is a static structural observation, not proof that every
descriptor is reachable on a retail B700. Local decoded firmware is required.
This emits metadata and labels; it never contacts a camera or alters a file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from ptp_emulate import MAIN_BASE, MAIN_SHA256


def label(image: bytes, pointer: int) -> str | None:
    if pointer == 0:
        return None
    offset = pointer - MAIN_BASE
    if not 0 <= offset < len(image) - 2 or offset & 1:
        raise ValueError("Invalid UTF-16 pointer")
    units = []
    for index in range(128):
        value = struct.unpack_from("<H", image, offset + index * 2)[0]
        if value == 0:
            return "".join(chr(unit) for unit in units)
        if not 0x20 <= value <= 0x7E:
            raise ValueError("Not a plain English label")
        units.append(value)
    raise ValueError("Unbounded label")


def row(image: bytes, address: int) -> dict:
    pointer, callback, geometry_0, geometry_1, row_id = struct.unpack_from(
        "<5I", image, address - MAIN_BASE)
    if callback and not MAIN_BASE <= callback < 0x00710000:
        raise ValueError("Not a plausible native callback")
    if row_id > 0xFFFF:
        raise ValueError("Not a bounded row ID")
    text = label(image, pointer)
    return {"address": f"0x{address:08x}", "label": text,
            "label_pointer": f"0x{pointer:08x}", "callback": f"0x{callback:08x}",
            "geometry_words": [f"0x{geometry_0:08x}", f"0x{geometry_1:08x}"],
            "row_id": f"0x{row_id:04x}"}


def scan(image: bytes) -> list[dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}")
    result = []
    for address in range(0x00759000, 0x0075F000 - 40, 4):
        children, packed, tag, auxiliary, flags = struct.unpack_from(
            "<5I", image, address + 20 - MAIN_BASE)
        count = packed & 0xFF
        if not (0x00752000 <= children < 0x00759000 and 1 <= count <= 64):
            continue
        if children + 20 * count > 0x00759000:
            continue
        try:
            header = row(image, address)
            child_rows = [row(image, children + 20 * i) for i in range(count)]
        except (ValueError, struct.error):
            continue
        header.update({"child_count": count, "children_address": f"0x{children:08x}",
                       "packed_options": f"0x{packed:08x}",
                       "tag_word": f"0x{tag:08x}", "auxiliary_word": f"0x{auxiliary:08x}",
                       "flags_word": f"0x{flags:08x}", "children": child_rows})
        result.append(header)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--summary", action="store_true", help="Omit the full descriptor list")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    image = args.main.read_bytes()
    descriptors = scan(image)
    selected = [item for item in descriptors if item["address"] == "0x0075a9f4"]
    if len(selected) != 1 or selected[0]["label"] != "Auto off" or selected[0]["child_count"] != 4:
        raise AssertionError("The known Auto-off descriptor did not match")
    report = {"scope": "plausible native menu metadata; reachability and active B700 GUI unproven",
              "main_sha256": MAIN_SHA256, "descriptor_count": len(descriptors),
              "unique_rendering_callbacks": len({item["callback"] for item in descriptors}),
              "all_descriptors_reachable": False,
              "mods_button_implemented": False,
              "auto_off_descriptor": selected[0]}
    if not args.summary:
        report["descriptors"] = descriptors
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
