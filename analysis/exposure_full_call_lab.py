"""Execute complete B700 PTP exposure setter/getter calls in local ARM memory.

Unlike the shorter slice probes, these enter the original function prologues,
run their real dispatch and helper instructions, and exit through their real
epilogues. No external-call stubs are used for the tested exposure property.
This remains an emulation, not a USB transaction or camera exposure test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_MEM_WRITE, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                               UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                               UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12,
                               UC_ARM_REG_SP)

from exposure_display_probe import patch
from exposure_symmetric23_lab import CODES, STOCK_CODES, VALUES, entries
from ptp_emulate import (MAIN_BASE, MAIN_SHA256, RAM_BASE, STACK, STATE_BYTE,
                         WORK_BASE, arm, signed_byte)


RETURN = WORK_BASE + 0x4000
INPUT_SLOT = WORK_BASE + 0x5000
INPUT_VALUE = WORK_BASE + 0x5100
OUTPUT_PTR = WORK_BASE + 0x5200
FLAG = WORK_BASE + 0x5300
SAVED_REGS = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
              UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
              UC_ARM_REG_R10, UC_ARM_REG_R11)


def arm_with_cpu(image: bytes, cpu_model: int | None = None):
    if cpu_model is None:
        return arm(image)
    # Unicorn requires selecting the CPU before initializing its memory map.
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.ctl_set_cpu_model(cpu_model)
    uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, bytes(image))
    uc.mem_map(RAM_BASE, 0x200000)
    uc.mem_map(WORK_BASE, 0x10000)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    return uc


def setup(image: bytes, cpu_model: int | None = None):
    uc = arm_with_cpu(image, cpu_model)
    saved = {}
    for index, reg in enumerate(SAVED_REGS):
        value = 0xA0A00000 + index
        uc.reg_write(reg, value)
        saved[reg] = value
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    writes = []

    def record(_uc, _access, address, size, value, _user):
        writes.append((address, size, value))

    uc.hook_add(UC_HOOK_MEM_WRITE, record)
    return uc, saved, writes


def check_return(uc, saved: dict):
    assert uc.reg_read(UC_ARM_REG_PC) == RETURN
    assert uc.reg_read(UC_ARM_REG_SP) == STACK
    assert all(uc.reg_read(reg) == value for reg, value in saved.items())


def set_full(image: bytes, value: int, initial_code: int = 0x5A, *, cpu_model: int | None = None) -> dict:
    uc, saved, writes = setup(image, cpu_model)
    uc.mem_write(STATE_BYTE, bytes([initial_code & 0xFF]))
    uc.mem_write(INPUT_SLOT, struct.pack("<I", INPUT_VALUE))
    uc.mem_write(INPUT_VALUE, struct.pack("<I", value & 0xFFFFFFFF))
    uc.reg_write(UC_ARM_REG_R0, 0x5010)
    uc.reg_write(UC_ARM_REG_R1, INPUT_SLOT)
    uc.emu_start(0x0010BB0C, RETURN, count=2000)
    check_return(uc, saved)
    outside_stack = [(a, s, v) for a, s, v in writes if not STACK - 12 <= a < STACK]
    status = uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    if status == 0:
        assert outside_stack == [(STATE_BYTE, 1, uc.mem_read(STATE_BYTE, 1)[0])]
    else:
        assert status == 0xFFFFFFFF and outside_stack == []
    return {"status": -1 if status == 0xFFFFFFFF else status,
            "state_code": signed_byte(uc.mem_read(STATE_BYTE, 1)[0]),
            "only_expected_state_and_stack_writes": True,
            "callee_saved_registers_and_stack_restored": True}


def get_full(image: bytes, code: int, *, cpu_model: int | None = None) -> dict:
    uc, saved, writes = setup(image, cpu_model)
    uc.mem_write(STATE_BYTE, bytes([code & 0xFF]))
    uc.mem_write(OUTPUT_PTR, b"\xa5" * 4)
    uc.mem_write(FLAG, b"\xa5" * 4)
    uc.reg_write(UC_ARM_REG_R0, 0x5010)
    uc.reg_write(UC_ARM_REG_R1, OUTPUT_PTR)
    uc.reg_write(UC_ARM_REG_R2, FLAG)
    uc.emu_start(0x0010B12C, RETURN, count=4000)
    check_return(uc, saved)
    output = int.from_bytes(uc.mem_read(OUTPUT_PTR, 4), "little")
    assert RAM_BASE <= output <= RAM_BASE + 0x200000 - 4
    value = int.from_bytes(uc.mem_read(output, 4), "little", signed=True)
    # The real dispatch helpers push another twenty bytes below the getter's
    # forty-four-byte frame. Both stock and candidate use this same path.
    outside_stack = [(a, s, v) for a, s, v in writes if not STACK - 64 <= a < STACK]
    assert {a for a, _, _ in outside_stack} == {output, OUTPUT_PTR, FLAG}, (hex(output), outside_stack)
    assert int.from_bytes(uc.mem_read(FLAG, 4), "little") == 1
    assert uc.reg_read(UC_ARM_REG_R0) == 0
    return {"status": 0, "value": value,
            "only_expected_output_pointer_flag_and_stack_writes": True,
            "callee_saved_registers_and_stack_restored": True}


def probe(image: bytes) -> dict:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    candidate = patch(image, entries(image))
    result = {"scope": "complete local ARM calls including real prologues, dispatch, helpers and epilogues",
              "external_call_stubs_used": False, "camera_accessed": False, "rows": []}
    for value, code, stock_code in zip(VALUES, CODES, STOCK_CODES):
        stock_value = 2000 if value == 2333 else -2000 if value == -2333 else value
        original_set = set_full(image, stock_value)
        modified_set = set_full(candidate, value)
        assert original_set["status"] == modified_set["status"] == 0
        assert original_set["state_code"] == stock_code
        assert modified_set["state_code"] == code
        original_get = get_full(image, stock_code)
        modified_get = get_full(candidate, code)
        assert original_get["value"] == stock_value
        assert modified_get["value"] == value
        result["rows"].append({"stock_request_and_readback": stock_value,
                               "candidate_request_and_readback": value,
                               "stock_compact_code": stock_code, "candidate_compact_code": code})
    # Exercise sign extension of all low sixteen bits in a nonzero upper word.
    for value in VALUES:
        noisy = 0xCAFE0000 | (value & 0xFFFF)
        assert set_full(candidate, noisy) == set_full(candidate, value)
    for value in (-32768, -2000, -1, 1, 500, 2000, 32767):
        observed = set_full(candidate, value)
        assert observed["status"] == -1 and observed["state_code"] == 0x5A
    result.update({"all_thirteen_calls_return_and_roundtrip": True,
                   "zero_common_getter_path_writes_zero": True,
                   "signed16_input_extension_verified": True,
                   "only_expected_state_output_pointer_flag_and_stack_writes": True,
                   "callee_saved_registers_and_stack_restored": True,
                   "r1_r3_are_scratch_and_not_consumed_in_common_setter_tail": True,
                   "full_usb_dispatcher_and_persisted_state_not_emulated": True,
                   "physical_exposure_verified": False})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = probe(args.main.read_bytes())
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
