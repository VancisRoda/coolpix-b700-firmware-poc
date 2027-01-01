"""Probe actual B700 Nikon UI resources in expanded initialized RAM.

This runs the native string getter with the real initialized .data image and
an explicitly selected synthetic language byte. It also reads the nine native
Fn assignment rows and their separate count/pointer tables. No camera I/O.
Optional --candidate-data accepts a locally decoded candidate runtime section
so the native getter can verify resources after an actual repack/decode cycle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP, UC_CPU_ARM_926)

from ptp_emulate import WORK_BASE, RAM_BASE, STACK
from runtime_sections import MAIN_BASE, MAIN_SHA256, SECTIONS, extract_sections


DATA_BASE = 0xC0CEB800
LANGUAGE_BYTE = 0xC1D4BE48
LANGUAGE_TABLES = 0xC0D6D838
ENGLISH_INDEX = 1
ENGLISH_TABLE = 0xC0D78C00
LANGUAGE_COUNT = 37
ENGLISH_RESOURCE_COUNT = 1976
FN_ROWS = 0xC1001B34
FN_COUNT_WORD = 0x00A75AE8
FN_POINTER_WORD = 0x00A75B4C
GET_STRING = 0x00678674
RETURN = WORK_BASE + 0x4000
FN_RESOURCE_IDS = (0x2E, 0x31, 0x4E, 0x85, 0x98, 0x9C, 0xAA, 0xC7, 0x241)
FN_BITMAP_IDS = (0x68F, 0x690, 0x1AE, 0x1AF, 0x424, 0x25F, 0x1AD, 0x1AB, 0x2DD)
# Compatibility for earlier private probes; these values are bitmap IDs.
FN_ACTION_KEYS = FN_BITMAP_IDS
RESOURCE_IDS = {"fn_button": 0x320, "auto_off": 0x20F, "auto_off_last_choice": 0x256,
                "firmware_version": 0x217, "peaking": 0x215, "exposure_bracketing": 0x42}


def ui_arm(main_image: bytes, data: bytes, language: int = ENGLISH_INDEX):
    if len(data) != SECTIONS["data"]["expanded_bytes"]:
        raise ValueError("Unexpected runtime.data length")
    if not 0 <= language < LANGUAGE_COUNT:
        raise ValueError("Language index outside the observed table")
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.ctl_set_cpu_model(UC_CPU_ARM_926)  # Select before initializing memory.
    uc.mem_map(MAIN_BASE, (len(main_image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, main_image)
    uc.mem_map(RAM_BASE, 0x200000)
    uc.mem_map(WORK_BASE, 0x10000)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    page = DATA_BASE & ~0xFFF
    size = (DATA_BASE - page + len(data) + 0xFFF) & ~0xFFF
    uc.mem_map(page, size)
    uc.mem_write(DATA_BASE, data)
    uc.mem_write(LANGUAGE_BYTE, bytes([language]))
    return uc


def resource_text(main_image: bytes, data: bytes, resource_id: int,
                  language: int = ENGLISH_INDEX) -> dict:
    if not 0 <= resource_id < ENGLISH_RESOURCE_COUNT:
        raise ValueError("Resource ID outside the observed pointer table")
    uc = ui_arm(main_image, data, language)
    uc.reg_write(UC_ARM_REG_R0, resource_id)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(GET_STRING, RETURN, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native Nikon string lookup did not return")
    pointer = uc.reg_read(UC_ARM_REG_R0)
    units = bytearray()
    for index in range(256):
        unit = bytes(uc.mem_read(pointer + index * 2, 2))
        if unit == b"\0\0":
            break
        units.extend(unit)
    else:
        raise RuntimeError("Unbounded native UI string")
    return {"resource_id": f"0x{resource_id:04x}", "pointer": f"0x{pointer:08x}",
            "text": units.decode("utf-16le")}


def fn_assignments(main_image: bytes, data: bytes) -> list[dict]:
    count = struct.unpack_from("<I", main_image, FN_COUNT_WORD - MAIN_BASE)[0]
    pointer = struct.unpack_from("<I", main_image, FN_POINTER_WORD - MAIN_BASE)[0]
    if count != 9 or pointer != FN_ROWS:
        raise ValueError("Unexpected original Fn table/count mapping")
    result = []
    for index in range(count):
        address = pointer + 12 * index
        packed, bitmap, text_id = struct.unpack_from("<3I", data, address - DATA_BASE)
        if packed & 0xFFFF != index or bitmap != FN_BITMAP_IDS[index] or text_id != FN_RESOURCE_IDS[index]:
            raise AssertionError("Fn row does not match the audited native table")
        text = resource_text(main_image, data, text_id)
        result.append({"index": index, "address": f"0x{address:08x}",
                       "packed_row": f"0x{packed:08x}", "bitmap_resource_id": f"0x{bitmap:04x}",
                       "text_resource_id": f"0x{text_id:04x}", "english_text": text["text"]})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--candidate-data", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    main_image = args.main.read_bytes()
    if hashlib.sha256(main_image).hexdigest() != MAIN_SHA256:
        parser.error("Expected exact official V1.6 main.payload")
    sections, metadata = extract_sections(main_image)
    data = sections["data"]
    report = {"scope": "native Nikon resource getter with actual initialized RAM and a synthetic English language selection; no physical display/button test",
              "emulated_cpu": "ARM926",
              "runtime_data_sha256": metadata["sections"]["data"]["expanded_sha256"],
              "resource_getter": "0x00678674", "language_byte": "0xc1d4be48",
              "language_index": ENGLISH_INDEX, "language_tables": "0xc0d6d838",
              "language_table_count": LANGUAGE_COUNT, "english_table": "0xc0d78c00",
              "english_resource_count": ENGLISH_RESOURCE_COUNT,
              "stock_resources": {name: resource_text(main_image, data, number)
                                  for name, number in RESOURCE_IDS.items()},
              "native_fn_count_word": "0x00a75ae8", "native_fn_table_pointer_word": "0x00a75b4c",
              "native_fn_rows": fn_assignments(main_image, data),
              "new_fn_assignment_implemented": False, "physical_display_verified": False}
    if args.candidate_data:
        candidate = args.candidate_data.read_bytes()
        report["candidate_runtime_data_sha256"] = hashlib.sha256(candidate).hexdigest()
        report["candidate_resources"] = {name: resource_text(main_image, candidate, number)
                                         for name, number in RESOURCE_IDS.items()}
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
