"""Separate the native program getter from PTP's operational-state gate.

Runs complete official ARM926 functions in synthetic local RAM. No camera I/O,
instruction stubs, firmware changes or newly invented availability predicate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import UC_HOOK_MEM_READ
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                               UC_ARM_REG_R11, UC_ARM_REG_SP)

from menu_runtime_ui_lab import RETURN, ui_arm
from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK, WORK_BASE
from runtime_sections import extract_sections


PROGRAM_GETTER = 0x1CBE94
PTP_GETTER = 0x10B12C
STATUS_BYTE = 0xC1C0D330
ACTIVE_BYTE = 0xC1C006A4
MODE_INDEX_BYTE = 0xC1C10045
MODE_BACKEND_BYTE = 0xC1CFBCD9
OUTPUT_PTR = WORK_BASE + 0x5000
OUTPUT_FLAG = WORK_BASE + 0x5100
CALLEE_SAVED = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
MODES = {2: ("P", 2, 2), 4: ("S", 10, 4),
         5: ("A", 11, 3), 6: ("M", 12, 1)}


def machine(main: bytes, data: bytes, mode: int, status: int, active: int = 1):
    uc = ui_arm(main, data)
    uc.mem_write(ACTIVE_BYTE, bytes([active]))
    uc.mem_write(MODE_INDEX_BYTE, bytes([mode]))
    uc.mem_write(MODE_BACKEND_BYTE, b"\0")
    uc.mem_write(STATUS_BYTE, bytes([status]))
    saved = {reg: 0xA0A00000 + index for index, reg in enumerate(CALLEE_SAVED)}
    for reg, value in saved.items():
        uc.reg_write(reg, value)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    reads = []

    def record(_uc, _access, address, size, _value, _user):
        if address <= STATUS_BYTE < address + size:
            reads.append({"address": hex(address), "bytes": size})

    uc.hook_add(UC_HOOK_MEM_READ, record)
    return uc, saved, reads


def check_return(uc, saved: dict):
    if uc.reg_read(UC_ARM_REG_PC) != RETURN or uc.reg_read(UC_ARM_REG_SP) != STACK:
        raise AssertionError("Native function failed to return with its stack restored")
    if any(uc.reg_read(reg) != value for reg, value in saved.items()):
        raise AssertionError("Native function changed a callee-saved register")


def native_program(main: bytes, data: bytes, mode: int, status: int,
                   active: int = 1) -> dict:
    uc, saved, reads = machine(main, data, mode, status, active)
    uc.reg_write(UC_ARM_REG_R0, 2)
    uc.emu_start(PROGRAM_GETTER, RETURN, count=10_000)
    check_return(uc, saved)
    return {"mode_index": mode, "operational_status_byte": status,
            "active_byte": active, "native_program": uc.reg_read(UC_ARM_REG_R0),
            "status_byte_reads": reads, "full_native_return_and_preservation": True}


def native_ptp_program(main: bytes, data: bytes, mode: int, status: int) -> dict:
    uc, saved, reads = machine(main, data, mode, status)
    uc.reg_write(UC_ARM_REG_R0, 0x500E)
    uc.reg_write(UC_ARM_REG_R1, OUTPUT_PTR)
    uc.reg_write(UC_ARM_REG_R2, OUTPUT_FLAG)
    uc.emu_start(PTP_GETTER, RETURN, count=10_000)
    check_return(uc, saved)
    pointer = int.from_bytes(uc.mem_read(OUTPUT_PTR, 4), "little")
    value = int.from_bytes(uc.mem_read(pointer, 4), "little")
    if uc.reg_read(UC_ARM_REG_R0) != 0:
        raise AssertionError("Native PTP getter returned an unexpected status")
    return {"mode_index": mode, "operational_status_byte": status,
            "property_500e_value": value, "status_byte_reads": reads,
            "full_native_return_and_preservation": True}


def sdk_descriptor(main: bytes, data: bytes) -> dict:
    uc, saved, _ = machine(main, data, 2, 0)
    uc.reg_write(UC_ARM_REG_R0, 0x115)
    uc.emu_start(0x1EFDB0, RETURN, count=10_000)
    check_return(uc, saved)
    pointer = uc.reg_read(UC_ARM_REG_R0)
    if pointer != 0x75CEF8:
        raise AssertionError("Native descriptor lookup returned an unexpected record")
    words = struct.unpack_from("<10I", main, pointer - MAIN_BASE)
    callback = words[2]
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(callback, RETURN, count=100)
    check_return(uc, saved)
    if uc.reg_read(UC_ARM_REG_R0) != 0:
        raise AssertionError("Descriptor callback no longer returns zero")
    sdk_words = struct.unpack_from("<6I", main, 0x74E3C0 - MAIN_BASE)
    if sdk_words != (0x53, 0x1DEF5C, 0xEE274, 0x202190, 0, 0):
        raise AssertionError("SDK AEB binding differs")
    return {"sdk_record": "0x74e3c0", "six_words": [hex(word) for word in sdk_words],
            "native_descriptor_lookup": "0x1efdb0", "descriptor_id": "0x115",
            "descriptor_address": hex(pointer), "record_bytes": 40,
            "callback": hex(callback), "callback_returns_zero": True,
            "callback_is_a_complete_aeb_availability_validator": False,
            "retail_normal_menu_reachability_established_by_this_probe": False}


def direct_ui_program_callers(main: bytes) -> list[str]:
    # These bounds are a previously traced actual initialized-resource display
    # path, not a scan of packed assets for coincidental branch-shaped words.
    result = []
    for address in range(0x22EFA0, 0x22F168, 4):
        word = struct.unpack_from("<I", main, address - MAIN_BASE)[0]
        if word >> 24 != 0xEB:
            continue
        delta = word & 0xFFFFFF
        delta -= (1 << 24) if delta & (1 << 23) else 0
        if address + 8 + delta * 4 == PROGRAM_GETTER:
            result.append(hex(address))
    if not result:
        raise AssertionError("Known native UI program-getter call disappeared")
    return result


def run(main: bytes) -> dict:
    if hashlib.sha256(main).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(main)
    data = sections["data"]
    program, ptp = [], []
    for mode, (name, expected, ptp_expected) in MODES.items():
        for status in (0, 1, 2):
            row = native_program(main, data, mode, status)
            row["synthetic_mode_name"] = name
            if row["native_program"] != expected or row["status_byte_reads"]:
                raise AssertionError("Program getter unexpectedly depends on PTP operational state")
            program.append(row)
            row = native_ptp_program(main, data, mode, status)
            if row["property_500e_value"] != (ptp_expected if status == 2 else 0x8010):
                raise AssertionError("PTP mode-property operational-state behavior differs")
            if not row["status_byte_reads"]:
                raise AssertionError("PTP mode getter did not consult its operational byte")
            ptp.append(row)
    inactive = native_program(main, data, 2, 2, active=0)
    if inactive["native_program"] != 0:
        raise AssertionError("Inactive program-state path differs")
    return {"scope": "complete stock ARM926 functions in synthetic initialized RAM; no physical GUI or USB test",
            "input_main_sha256": MAIN_SHA256, "instruction_or_external_call_stubs": False,
            "program_getter": hex(PROGRAM_GETTER), "operational_byte": hex(STATUS_BYTE),
            "mode_fixture": {"active_byte": hex(ACTIVE_BYTE), "active_value": 1,
                             "mode_index_byte": hex(MODE_INDEX_BYTE),
                             "backend_byte": hex(MODE_BACKEND_BYTE), "backend_value": 0},
            "native_program_results": program, "ptp_500e_results": ptp,
            "inactive_program_fixture": inactive,
            "actual_ui_direct_program_calls": direct_ui_program_callers(main),
            "sdk_aeb_descriptor": sdk_descriptor(main, data),
            "conclusions": ["The program getter can return P/S/A/M without operational status2.",
                            "The status2 check changes PTP property500E's result.",
                            "Its meaning as a standalone camera photo-state gate is unproven.",
                            "Mode alone is insufficient for all documented AEB interactions."],
            "manual_constraints": {"source_url": "https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=96",
                                   "locator": "printed82 / PDF96; printed140 / PDF154",
                                   "paraphrase": "AEB is unavailable in M and with self-timer, smile timer or Monochrome. Continuous, AEB and multiple exposure are mutually exclusive.",
                                   "complete_native_gui_validator_identified": False},
            "hardware_tested": False, "firmware_modified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = run(args.main.read_bytes())
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
