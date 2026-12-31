"""Check the B700 V1.6 exposure overlay's compact-code-to-label routing.

The first integrated +23 candidate changed the menu mapping and text, but
left the on-screen value switch recognizing +20 only. V2 adjusts that switch
and its negative-code offset. This executes original ARM instructions in
memory; it does not write a firmware file or contact a camera.

Run: python analysis/exposure_display_probe.py --main build/main.payload
Requires: pip install unicorn
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_PC

from exposure_integrated_probe import PATCHES as V1_PATCHES
from ptp_emulate import MAIN_BASE, MAIN_SHA256, arm, display_index, menu_index_to_code


V2_PATCHES = (
    (0x0022E7BC, "030050e2", "060050e2"),  # +20 comparison -> +23
    (0x0022E7C4, "280090e2", "2b0090e2"),  # preserve negative labels
)
STOCK_CODES = (20, 17, 13, 10, 7, 3, -3, -7, -10, -13, -17, -20)
V2_CODES = (23,) + STOCK_CODES[1:]


def patch(image: bytes, entries: tuple) -> bytes:
    result = bytearray(image)
    for address, before_hex, after_hex in entries:
        before, after = bytes.fromhex(before_hex), bytes.fromhex(after_hex)
        offset = address - MAIN_BASE
        if result[offset:offset + len(before)] != before:
            raise ValueError(f"Unexpected original bytes at {address:#x}")
        result[offset:offset + len(after)] = after
    return bytes(result)


def label_route(image: bytes, code: int) -> dict[str, str]:
    uc = arm(image)
    uc.reg_write(UC_ARM_REG_R0, code & 0xFFFFFFFF)
    stops = {0x0022E858: "label", 0x0022E860: "fallthrough",
             0x0022E7F0: "special_formatter"}
    reached: list[int] = []

    def stop(emulator, address, _size, _data):
        if address == 0x0022E7F0 and emulator.reg_read(UC_ARM_REG_R0) != 4:
            return  # The conditional formatter is not used; continue to fallthrough.
        if address in stops:
            reached.append(address)
            emulator.emu_stop()

    uc.hook_add(UC_HOOK_CODE, stop)
    uc.emu_start(0x0022E790, 0x0022E880, count=100)
    if len(reached) != 1 or uc.reg_read(UC_ARM_REG_PC) != reached[0]:
        raise RuntimeError(f"Unexpected overlay path for compact code {code}")
    result = {"path": stops[reached[0]]}
    if reached[0] == 0x0022E858:
        result["label_pointer"] = f"0x{uc.reg_read(UC_ARM_REG_R2):08x}"
    return result


def menu_label_route(image: bytes, index: int) -> dict[str, str]:
    """Run the neighboring index-to-label jump table, excluding its drawing call."""
    uc = arm(image)
    uc.reg_write(UC_ARM_REG_R0, index)
    stops = {0x0022E9EC: "label", 0x0022E9A0: "zero_special"}
    reached: list[int] = []

    def stop(emulator, address, _size, _data):
        if address in stops:
            reached.append(address)
            emulator.emu_stop()

    uc.hook_add(UC_HOOK_CODE, stop)
    uc.emu_start(0x0022E94C, 0x0022E9F4, count=100)
    if len(reached) != 1 or uc.reg_read(UC_ARM_REG_PC) != reached[0]:
        raise RuntimeError(f"Unexpected menu-label path for index {index}")
    result = {"path": stops[reached[0]]}
    if reached[0] == 0x0022E9EC:
        result["label_pointer"] = f"0x{uc.reg_read(UC_ARM_REG_R2):08x}"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    args = parser.parse_args()
    original = args.main.read_bytes()
    if hashlib.sha256(original).hexdigest() != MAIN_SHA256:
        parser.error(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}")
    v1 = patch(original, V1_PATCHES)
    v2 = patch(v1, V2_PATCHES)

    stock_routes = [label_route(original, code) for code in STOCK_CODES]
    v2_routes = [label_route(v2, code) for code in V2_CODES]
    assert v2_routes == stock_routes
    assert label_route(v1, 23)["path"] == "fallthrough"
    assert tuple(menu_index_to_code(v2, i) for i in range(13))[0] == 23
    assert display_index(v2, 23) == 0
    stock_menu_labels = [menu_label_route(original, i) for i in range(13)]
    v2_menu_labels = [menu_label_route(v2, i) for i in range(13)]
    assert stock_menu_labels == v2_menu_labels
    assert v2_menu_labels[0] == {"path": "label", "label_pointer": "0x007b0da0"}
    for address in (0x007B0D1E, 0x007B0DA0):
        assert v2[address - MAIN_BASE:address - MAIN_BASE + 8].decode("utf-16le") == "+2.3"
    print(json.dumps({
        "scope": "in-memory ARM overlay routing; no on-camera verification",
        "previous_candidate_code_23_path": label_route(v1, 23),
        "v2_code_23_path": label_route(v2, 23),
        "stock_and_v2_other_label_routes_equal": True,
        "menu_index_zero_label_path": v2_menu_labels[0],
        "stock_and_v2_menu_label_routes_equal": True,
        "menu_index_zero_code": menu_index_to_code(v2, 0),
        "display_index_for_code_23": display_index(v2, 23),
        "physical_exposure_verified": False,
    }, indent=2))


if __name__ == "__main__":
    main()
