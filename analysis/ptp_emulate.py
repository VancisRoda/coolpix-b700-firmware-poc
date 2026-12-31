"""Emulate the B700 V1.6 PTP exposure setter/getter using a local main.payload.

Only the caller's decoded official Nikon image is read. No firmware bytes are
included in this repository, and this script neither builds nor installs one.

Run: python analysis/ptp_emulate.py --main build/main.payload
Requires: pip install unicorn
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R4
from unicorn.arm_const import UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_SP


MAIN_SHA256 = "3f1481123333d0e442bd5371d335b5983d6028d3c0f5f50c6e54d53c37c26da7"
MAIN_BASE = 0x000C0000
RAM_BASE = 0xC1C00000
STATE_BYTE = 0xC1C00697
WORK_BASE = 0x20000000
OUTPUT = WORK_BASE + 0x1000
FLAG = WORK_BASE + 0x2000
OUTPUT_PTR = WORK_BASE + 0x3000
STACK = WORK_BASE + 0xF000

# The two experimental variants replace exactly one instruction in main.payload.
PATCHES = {
    "stock": None,
    "ptp-remap": (0x4BD7C, bytes.fromhex("1100a003"), bytes.fromhex("1400a003")),
    "ptp-code23": (0x4BD88, bytes.fromhex("1400a003"), bytes.fromhex("1700a003")),
}
VALUES = (-2333, -2000, -1666, -1333, -1000, -666, -333,
          0, 333, 500, 666, 1000, 1333, 1666, 2000, 2333)


def signed_byte(value: int) -> int:
    return value - 256 if value & 0x80 else value


def arm(image: bytes | bytearray) -> Uc:
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, bytes(image))
    uc.mem_map(RAM_BASE, 0x200000)
    uc.mem_map(WORK_BASE, 0x10000)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    return uc


def setter(image: bytes | bytearray, value: int) -> dict[str, int | None]:
    uc = arm(image)
    uc.mem_write(STATE_BYTE, b"\x5a")
    uc.reg_write(UC_ARM_REG_R2, value & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R4, 0)
    # Starts after a call outside the value-comparison sequence. Ends just
    # before the common return instruction. Branch helpers are real ARM code.
    uc.emu_start(0x0010BD38, 0x0010BEE0, count=1000)
    if uc.reg_read(UC_ARM_REG_PC) != 0x0010BEE0:
        raise RuntimeError(f"Setter stopped unexpectedly at {uc.reg_read(UC_ARM_REG_PC):#x}")
    status = uc.reg_read(UC_ARM_REG_R4) & 0xFFFFFFFF
    raw = uc.mem_read(STATE_BYTE, 1)[0]
    return {"status": -1 if status == 0xFFFFFFFF else status,
            "state_code": None if raw == 0x5A else signed_byte(raw)}


def getter(image: bytes, code: int) -> dict[str, int | str | None]:
    uc = arm(image)
    uc.mem_write(STATE_BYTE, bytes([code & 0xFF]))
    uc.mem_write(OUTPUT, b"\xa5\xa5\xa5\xa5")
    uc.reg_write(UC_ARM_REG_R4, OUTPUT)
    uc.reg_write(UC_ARM_REG_R6, OUTPUT_PTR)
    uc.reg_write(UC_ARM_REG_R7, FLAG)
    reached: list[int] = []

    def stop_at_branch(emulator: Uc, address: int, _size: int, _data: object) -> None:
        if address in (0x0010BA4C, 0x0010B958):
            reached.append(address)
            emulator.emu_stop()

    uc.hook_add(UC_HOOK_CODE, stop_at_branch)
    uc.emu_start(0x0010B428, 0x0010BA60, count=1000)
    if len(reached) != 1:
        raise RuntimeError(f"Getter stopped unexpectedly: {reached}")
    raw = bytes(uc.mem_read(OUTPUT, 4))
    return {"branch": "value" if reached[0] == 0x0010BA4C else "default_zero",
            "ptp_value": None if raw == b"\xa5\xa5\xa5\xa5" else int.from_bytes(raw, "little", signed=True)}


def display_index(image: bytes, code: int) -> int:
    uc = arm(image)
    uc.mem_write(STATE_BYTE, bytes([code & 0xFF]))
    end = WORK_BASE + 0x4000
    uc.reg_write(UC_ARM_REG_LR, end)
    uc.emu_start(0x00174960, end, count=1000)
    if uc.reg_read(UC_ARM_REG_PC) != end:
        raise RuntimeError(f"Index conversion stopped unexpectedly at {uc.reg_read(UC_ARM_REG_PC):#x}")
    return uc.reg_read(UC_ARM_REG_R0)


def menu_index_to_code(image: bytes, index: int) -> int:
    uc = arm(image)
    uc.reg_write(UC_ARM_REG_R0, index)
    # Stop before the common helper stores the selected compact value.
    uc.emu_start(0x001749FC, 0x00174A20, count=1000)
    if uc.reg_read(UC_ARM_REG_PC) != 0x00174A20:
        raise RuntimeError(f"Menu conversion stopped unexpectedly at {uc.reg_read(UC_ARM_REG_PC):#x}")
    return signed_byte(uc.reg_read(UC_ARM_REG_R0) & 0xFF)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", required=True, type=Path, help="locally decoded official V1.6 main.payload")
    args = parser.parse_args()
    original = args.main.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    if digest != MAIN_SHA256:
        parser.error(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}; got {digest}")

    results = {}
    for name, patch in PATCHES.items():
        image = bytearray(original)
        if patch:
            offset, before, after = patch
            if image[offset:offset + 4] != before:
                raise RuntimeError(f"{name}: unexpected instruction at {offset:#x}")
            image[offset:offset + 4] = after
        results[name] = {str(value): setter(image, value) for value in VALUES}

    # The getter is unchanged in both experimental variants. This verifies
    # whether the proposed internal +23 code has a matching PTP conversion.
    results["getter"] = {str(code): getter(original, code) for code in (17, 20, 23, -20)}
    results["display_index"] = {str(code): display_index(original, code)
                                for code in (17, 20, 23, 0, -20)}
    results["menu_index_to_code"] = {str(index): menu_index_to_code(original, index)
                                     for index in range(13)}
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
