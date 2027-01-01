"""Check a narrow named-camera XML dictionary without calling its commands.

Numeric dictionary IDs and names do not establish a native getter ABI or a
returned structure size. This offline scanner intentionally makes no runtime
camera calls and emits no untyped property values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from video_mode_scan import MAIN_BASE, MAIN_SHA256


SELECTED = {
    "CamSrCcdInfo": (0x102, 0x00C42538, 0x00C435A0),
    "CamPhotosensorControl": (0x163, 0x00C42A60, 0x00C444B8),
    "CamPhotosensorSignal": (0x164, 0x00C42A78, 0x00C439D8),
}


def probe(main: bytes) -> dict:
    if hashlib.sha256(main).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")

    def words(address):
        return struct.unpack_from("<6I", main, address - MAIN_BASE)

    def string(address):
        offset = address - MAIN_BASE
        if not 0 <= offset < len(main):
            raise ValueError("String pointer is outside the provided image")
        end = main.index(0, offset)
        if end - offset > 64:
            raise ValueError("Selected dictionary label is unexpectedly long")
        return main[offset:end].decode("ascii")

    entries = []
    for name, (expected_id, first, second) in SELECTED.items():
        locations = []
        for address in (first, second):
            row = words(address)
            if row[0] != expected_id or string(row[1]) != name:
                raise AssertionError("Selected named dictionary entry changed")
            locations.append({"entry_address": hex(address),
                              "name_pointer": hex(row[1]),
                              "raw_type_flags": hex(row[2]),
                              "raw_word3": hex(row[3]),
                              "raw_word4": hex(row[4]),
                              "raw_word5": hex(row[5])})
        entries.append({"name": name, "dictionary_id": hex(expected_id),
                        "locations": locations,
                        "native_getter_address_verified": False,
                        "native_return_size_verified": False,
                        "imaging_sensor_semantics_verified": False})

    wrappers = []
    for address, name, expected_child in (
            (0x00C445A8, "Set", 0x00C43B0C),
            (0x00C445C0, "Get", 0x00C42DA4),
            (0x00C445D8, "Execute", 0x00C42BAC)):
        row = words(address)
        if string(row[1]) != name or row[4] != expected_child:
            raise AssertionError("Camera XML wrapper structure changed")
        wrappers.append({"name": name, "entry_address": hex(address),
                         "dictionary_child": hex(row[4])})
    if struct.unpack_from("<I", main, 0x00C11270 - MAIN_BASE)[0] != 0x00C4461C:
        raise AssertionError("SXC root dictionary pointer changed")
    if string(0x00C112DC) != "sxc":
        raise AssertionError("SXC protocol name changed")
    return {"scope": "narrow typed XML command dictionary inventory; no commands executed",
            "main_sha256": MAIN_SHA256, "record_stride_bytes": 24,
            "protocol_name": "sxc", "root_pointer_location": "0x00c11270",
            "root_dictionary": "0x00c4461c", "wrappers": wrappers,
            "entries": entries,
            "interpretation": "Names and XML dictionary IDs only; neither a callable getter nor a typed imaging-sensor result is established",
            "camera_queries_executed": 0,
            "untyped_property_bytes_serialized": 0,
            "sensor_mode_patch_based_on_dictionary": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = json.dumps(probe(args.main.read_bytes()), indent=2) + "\n"
    if args.json:
        args.json.write_text(result, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    main()
