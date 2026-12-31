"""Probe B700 V1.6 video mode classes and menu labels from local official ARM code.

The two outputs have no proven crosswalk. This does not select modes or alter
firmware. Run: python analysis/video_path_probe.py --main build/main.payload
Requires: pip install unicorn
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP

from video_mode_scan import MAIN_BASE, MAIN_SHA256, scan


CLASS_FUNCTION = 0x003FBF6C
HEIGHT_SCALE_CALLBACK = 0x000CE0C8
GEOMETRY_OVERRIDE_FLAG_FUNCTION = 0x004F84F0
RETURN_SENTINEL = 0x20000000
STACK = RETURN_SENTINEL + 0xF000
MENU_FIRST = 0x007577D0
MENU_LAST = 0x00757870
MENU_RECORD_BYTES = 20
INTERESTING_MODES = (1, 5, 6, 13, 14, 23, 24, 29, 30, 31, 32)


def mode_classes(image: bytes) -> dict[int, int]:
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, image)
    uc.mem_map(RETURN_SENTINEL, 0x1000)
    results = {}
    for mode_id in range(34):
        uc.reg_write(UC_ARM_REG_R0, mode_id)
        uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL)
        uc.emu_start(CLASS_FUNCTION, RETURN_SENTINEL, count=100)
        if uc.reg_read(UC_ARM_REG_PC) != RETURN_SENTINEL:
            raise RuntimeError(f"Mode {mode_id} did not return as expected")
        results[mode_id] = uc.reg_read(UC_ARM_REG_R0)
    return results


def height_scale_flags(image: bytes) -> dict[int, int]:
    """Run the callback installed at the height selector's RAM function slot."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, image)
    uc.mem_map(RETURN_SENTINEL, 0x10000)
    results = {}
    for mode_id in range(34):
        uc.reg_write(UC_ARM_REG_R0, mode_id)
        uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.emu_start(HEIGHT_SCALE_CALLBACK, RETURN_SENTINEL, count=100)
        if uc.reg_read(UC_ARM_REG_PC) != RETURN_SENTINEL:
            raise RuntimeError(f"Height callback for mode {mode_id} did not return")
        results[mode_id] = uc.reg_read(UC_ARM_REG_R0)
    return results


def geometry_override_flags(image: bytes) -> dict[int, list[int]]:
    """Read descriptor positions used before a runtime width/height override."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, image)
    uc.mem_map(RETURN_SENTINEL, 0x10000)
    results = {}
    for mode_id in range(34):
        values = []
        for descriptor_position in (0, 3):
            uc.reg_write(UC_ARM_REG_R0, mode_id)
            uc.reg_write(UC_ARM_REG_R1, descriptor_position)
            uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL)
            uc.reg_write(UC_ARM_REG_SP, STACK)
            uc.emu_start(GEOMETRY_OVERRIDE_FLAG_FUNCTION, RETURN_SENTINEL, count=100)
            if uc.reg_read(UC_ARM_REG_PC) != RETURN_SENTINEL:
                raise RuntimeError(f"Geometry flag for mode {mode_id} did not return")
            values.append(uc.reg_read(UC_ARM_REG_R0))
        results[mode_id] = values
    return results


def utf16z(image: bytes, address: int) -> str:
    start = address - MAIN_BASE
    if not 0 <= start < len(image):
        raise ValueError(f"String address outside image: {address:#x}")
    end = start
    while end + 1 < len(image) and image[end:end + 2] != b"\x00\x00" and end - start < 80:
        end += 2
    return image[start:end].decode("utf-16le")


def menu_entries(image: bytes) -> list[dict[str, int | str]]:
    entries = []
    for address in range(MENU_FIRST, MENU_LAST + 1, MENU_RECORD_BYTES):
        item_id, label_pointer, handler, _arg1, _arg2 = struct.unpack_from(
            "<5I", image, address - MAIN_BASE
        )
        if handler not in (0, 0x000D45E0):
            raise ValueError(f"Unexpected movie-option handler at {address:#x}")
        entries.append({"menu_item_id": item_id, "label": utf16z(image, label_pointer)})
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    args = parser.parse_args()
    image = args.main.read_bytes()
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        parser.error(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}")
    modes = scan(image)
    classes = mode_classes(image)
    height_flags = height_scale_flags(image)
    geometry_flags = geometry_override_flags(image)
    selected = [
        {"mode_id": mode_id, "width": modes[mode_id]["width"],
         "height": modes[mode_id]["height"], "recorder_class": classes[mode_id],
         "capture_category": modes[mode_id]["config_category"],
         "height_scale_callback_flag": height_flags[mode_id],
         "geometry_override_descriptor_flags_0_and_3": geometry_flags[mode_id]}
        for mode_id in INTERESTING_MODES
    ]
    print(json.dumps({
        "scope": "official ARM code and resource data; no on-camera mode mapping",
        "selected_internal_modes": selected,
        "movie_option_menu_entries": menu_entries(image),
        "menu_id_to_internal_mode_id_proven": False,
    }, indent=2))


if __name__ == "__main__":
    main()
