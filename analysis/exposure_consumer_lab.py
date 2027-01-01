"""Run a later B700 scalar-adjustment consumer under an explicit RAM fixture.

This runs the real 0x4431e0 helper and 0x43f290 scalar routine, without call
stubs, for a neutral synthetic runtime state. The helper uses its fallback
branch in this fixture. A connection from the earlier +0x71 capture field to
this consumer's root+0xd1 field is NOT established. The result is not a claim
about sensor exposure, brightness, or which branch the actual camera uses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_SP)

from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK, WORK_BASE, arm


ROOT = 0xC1C97C74
CONTEXT_POINTER = 0xC1C8BC84
CONTEXT_FIXTURE = WORK_BASE + 0x8000
TABLE = 0x00C13B00
RETURN = WORK_BASE + 0x4000
SAVED = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
         UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)


def signed32(value: int) -> int:
    return value - 0x100000000 if value & 0x80000000 else value


class Consumer:
    def __init__(self, image: bytes):
        self.uc = arm(image)

    def call(self, entry: int, code: int, direction: int = 1, quantity: int = 4096) -> dict:
        uc = self.uc
        uc.mem_write(CONTEXT_POINTER, struct.pack("<I", CONTEXT_FIXTURE))
        uc.mem_write(CONTEXT_FIXTURE, b"\0" * 0x800)
        uc.mem_write(ROOT + 0xCE, b"\0")  # Explicit fallback branch fixture.
        uc.mem_write(ROOT + 0xD1, bytes([code & 0xFF]))
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RETURN)
        saved = {}
        for index, reg in enumerate(SAVED):
            value = 0xA0A00000 + index
            uc.reg_write(reg, value)
            saved[reg] = value
        uc.reg_write(UC_ARM_REG_R0, (code if entry == 0x004431E0 else direction) & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R1, quantity)
        uc.emu_start(entry, RETURN, count=100000)
        assert uc.reg_read(UC_ARM_REG_PC) == RETURN
        assert uc.reg_read(UC_ARM_REG_SP) == STACK
        assert all(uc.reg_read(reg) == value for reg, value in saved.items())
        return {"r0": uc.reg_read(UC_ARM_REG_R0),
                "context_low_byte": uc.mem_read(CONTEXT_FIXTURE + 0x4F8, 1)[0]}

    def pack_d1(self, code: int) -> int:
        uc = self.uc
        uc.mem_write(ROOT + 0xD1, bytes([code & 0xFF]))
        uc.mem_write(CONTEXT_FIXTURE + 0x4F8, b"\0" * 4)
        uc.reg_write(UC_ARM_REG_R4, ROOT)
        uc.reg_write(UC_ARM_REG_R2, CONTEXT_FIXTURE)
        uc.reg_write(UC_ARM_REG_R0, 0)
        uc.emu_start(0x004E1B9C, 0x004E1BA8, count=100)
        assert uc.reg_read(UC_ARM_REG_PC) == 0x004E1BA8
        value = int.from_bytes(uc.mem_read(CONTEXT_FIXTURE + 0x4F8, 4), "little")
        assert value == (code & 0xFF) << 8
        return value


def probe(image: bytes) -> dict:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    # Check the actual root and lookup-table literals used by this consumer.
    assert struct.unpack_from("<I", image, 0x0043FAA8 - MAIN_BASE)[0] == ROOT
    assert struct.unpack_from("<I", image, 0x0043FAE8 - MAIN_BASE)[0] == TABLE
    assert struct.unpack_from("<I", image, 0x004E1D5C - MAIN_BASE)[0] == ROOT
    coefficients = [struct.unpack_from("<H", image, TABLE - MAIN_BASE + 2 * i)[0] for i in range(61)]
    machine = Consumer(image)
    inputs = sorted(set(range(-43, 44)) | {-128, -31, -30, -29, 29, 30, 31, 127})
    observed = []
    quantity = 4096
    for code in inputs:
        transformed = machine.call(0x004431E0, code)
        adjusted = signed32(transformed["r0"])
        assert adjusted == code - 1 and transformed["context_low_byte"] == 0xFF
        index = min(60, max(0, adjusted + 30))
        coefficient = coefficients[index]
        multiplication = machine.call(0x0043F290, code, direction=1, quantity=quantity)["r0"]
        division = machine.call(0x0043F290, code, direction=0, quantity=quantity)["r0"]
        if adjusted == 0:
            assert multiplication == division == quantity
        else:
            assert multiplication == max(1, quantity * coefficient >> 8)
            assert division == max(1, (quantity << 8) // coefficient)
        observed.append({"input_signed_byte": code, "helper_output": adjusted,
                         "bounded_table_index": index, "table_coefficient": coefficient,
                         "multiply_result_for_4096": multiplication,
                         "divide_result_for_4096": division,
                         "packed_d1_word_from_zero_base": machine.pack_d1(code)})
    chosen = {-128, -43, -31, -30, -29, -23, -20, 0, 1, 20, 23, 29, 30, 31, 43, 127}
    return {
        "scope": "real complete scalar-consumer calls under synthetic neutral RAM fixture",
        "official_main_sha256": MAIN_SHA256,
        "consumer_entry": "0x43f290", "helper_entry": "0x4431e0",
        "input_field": "0xc1c97c74+0xd1", "table_address": hex(TABLE),
        "external_call_stubs_used": False,
        "synthetic_ram_configuration": {
            "unspecified_mapped_ram": "zero-initialized",
            "root_plus_0xce": 0,
            "context_pointer_redirected_to_local_emulated_buffer": True,
            "actual_camera_runtime_branch_verified": False,
        },
        "helper_fallback_transform": "input signed value minus one; context low byte becomes 0xff",
        "transformed_value_bounds_before_lookup": [-30, 30],
        "number_of_table_entries": 61,
        "input_cases_executed": len(inputs),
        "all_codes_minus43_through_plus43_executed": True,
        "callee_saved_registers_and_stack_restored": True,
        "selected_observations": [row for row in observed if row["input_signed_byte"] in chosen],
        "input_43_uses_same_table_coefficient_as_31": True,
        "input_minus43_uses_same_table_coefficient_as_minus29": True,
        "capture_builder_plus71_to_this_d1_route_proven": False,
        "root_d1_packing_route": {"read": "0x4e1b9c", "pack": "0x4e1d80",
                                  "destination_offset": "0x4f8 bits8-15",
                                  "all_tested_signed_bytes_preserved_in_packet_field": True},
        "camera_accessed": False, "physical_exposure_verified": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = probe(args.main.read_bytes())
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
