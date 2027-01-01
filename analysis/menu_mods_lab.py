"""Probe B700 V1.6 menu/timer changes against the caller's decoded image.

This executes the native Auto-off setter/getter slices and timer conversion.
It uses synthetic RAM and does not contact a camera or install firmware.
Requires unicorn; run with --main <official main.payload>.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from ptp_emulate import MAIN_BASE, MAIN_SHA256, WORK_BASE, arm


AUTO_OFF_60_PATCHES = (
    (0x000EB7EC, "08070000", "100e0000"),  # setter: longest choice 1800 -> 3600 s
    (0x000E8464, "dc050000", "e40c0000"),  # getter: compare duration minus 300
    (0x007573C4, "ba9d7900", "d4df7900"),  # this selectable row: existing 60-min text
)
ACTIVE_SECONDS = 0xC1C166B0
CONFIGURED_SECONDS = 0xC1C166B4
RETURN = WORK_BASE + 0x4000


def patched(image: bytes, patches=AUTO_OFF_60_PATCHES) -> bytes:
    result = bytearray(image)
    for address, before_hex, after_hex in patches:
        before, after = bytes.fromhex(before_hex), bytes.fromhex(after_hex)
        offset = address - MAIN_BASE
        if result[offset:offset + len(before)] != before:
            raise ValueError(f"Unexpected original bytes at {address:#x}")
        result[offset:offset + len(after)] = after
    return bytes(result)


def auto_off_set(image: bytes, index: int) -> tuple[int, int]:
    """Run after the stock cursor getter, stopping before persistence/UI calls."""
    uc = arm(image)
    uc.reg_write(UC_ARM_REG_R0, index)
    uc.mem_write(ACTIVE_SECONDS, b"\xa5" * 8)
    uc.emu_start(0x000EB2D8, 0x000EB30C, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != 0x000EB30C:
        raise RuntimeError("Auto-off setter did not reach the expected handoff")
    return struct.unpack("<2I", bytes(uc.mem_read(ACTIVE_SECONDS, 8)))


def auto_off_get(image: bytes, seconds: int) -> int:
    uc = arm(image)
    uc.mem_write(ACTIVE_SECONDS, struct.pack("<I", seconds))
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x000E79F8, RETURN, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Auto-off getter did not return")
    return uc.reg_read(UC_ARM_REG_R0)


def timer_units(image: bytes, seconds: int) -> int:
    """Run the native rounding helper and native ARM integer divide routine."""
    uc = arm(image)
    uc.reg_write(UC_ARM_REG_R0, seconds)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x00174504, RETURN, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Timer helper did not return")
    if (uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)) != (30, seconds + 29):
        raise RuntimeError("Unexpected timer divide operands")
    uc.emu_start(0x003AA7D0, RETURN, count=10000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native division did not return")
    return uc.reg_read(UC_ARM_REG_R0)


def string_at(image: bytes, address: int) -> str:
    offset = address - MAIN_BASE
    raw = bytearray()
    while offset + 2 <= len(image):
        unit = image[offset:offset + 2]
        if unit == b"\0\0":
            return raw.decode("utf-16le")
        raw.extend(unit)
        offset += 2
    raise ValueError("Unterminated string")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    stock = args.main.read_bytes()
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        parser.error(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}")
    candidate = patched(stock)
    expected = {"stock": [30, 60, 300, 1800], "auto-off-60m": [30, 60, 300, 3600]}
    report = {"scope": "native ARM slices with synthetic RAM; no physical timer, boot or persistence verification", "auto_off": {}}
    for name, image in (("stock", stock), ("auto-off-60m", candidate)):
        values = []
        for index, seconds in enumerate(expected[name]):
            active, configured = auto_off_set(image, index)
            inverse = auto_off_get(image, active)
            units = timer_units(image, active)
            if (active, configured, inverse, units) != (seconds, seconds, index, (seconds + 29) // 30):
                raise AssertionError((name, index, active, configured, inverse, units))
            if units > 255:
                raise AssertionError("Timer output would not fit its downstream byte")
            values.append({"index": index, "active_seconds": active, "configured_seconds": configured,
                           "inverse_index": inverse, "native_30_second_units": units})
        pointer = struct.unpack_from("<I", image, 0x007573C4 - MAIN_BASE)[0]
        report["auto_off"][name] = {"choices": values, "last_selectable_row_label": string_at(image, pointer)}
    report["auto_off"]["old_1800_seconds_after_patch_inverse"] = auto_off_get(candidate, 1800)
    report["auto_off"]["old_setting_migration_required"] = True
    report["auto_off"]["root_summary_graphics_not_verified"] = True
    report["physical_verification"] = False
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
