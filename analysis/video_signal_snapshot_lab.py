"""Original bounded video-geometry snapshot hook, executed only in emulation.

The hook observes the descriptor already prepared for the native signal
validator. It copies eleven named halfword fields into an owned 32-byte RAM
record, preserves the caller's registers/flags and tail-calls the original
validator. This is not a camera installer or a firmware journal: executable
and writable allocations below are explicit synthetic emulator inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR,
                               UC_ARM_REG_CPSR)

from video_geometry_960_lab import GeometryHarness
from video_runtime_context_lab import SCRATCH


CALLSITE = 0x003FC384
ORIGINAL_WORD = 0xEB03F193
VALIDATOR = 0x004F89D8
MODE_FIELD = 0xC1D29604
SYNTHETIC_CODE = 0x02000000
SYNTHETIC_SNAPSHOT = SCRATCH + 0xB000
SNAPSHOT_BYTES = 32
FIELDS = (
    ("requested_width", 0x64), ("requested_height", 0x66),
    ("destination_width", 0x68), ("destination_height", 0x6A),
    ("source_frame_width", 0x76), ("source_frame_height", 0x78),
    ("source_window_width", 0x7A), ("source_window_height", 0x7C),
    ("source_offset_x", 0x7E), ("source_offset_y", 0x80),
)
REGISTERS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
             UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
             UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
             UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_CPSR)


def branch_link(source: int, target: int) -> int:
    displacement = target - source - 8
    if displacement % 4 or not -(1 << 25) <= displacement < (1 << 25):
        raise ValueError("ARM BL destination is not reachable")
    return 0xEB000000 | ((displacement >> 2) & 0xFFFFFF)


def halfword(opcode: int, offset: int) -> int:
    if not 0 <= offset <= 255:
        raise ValueError("Halfword immediate is outside ARM's split 8-bit field")
    return opcode | ((offset & 0xF0) << 4) | (offset & 15)


def original_hook(snapshot: int, validator: int = VALIDATOR,
                  mode_field: int = MODE_FIELD) -> bytes:
    """Assemble original ARMv5 code; all absolute addresses are explicit inputs.

    State layout: u32 sequence (odd while writing), then ten descriptor u16s
    in FIELDS order, then u16 active_mode; six trailing bytes stay untouched.
    The owner must allocate/zero the state before attaching the callsite.
    """
    if snapshot % 4 or not 0 <= snapshot <= 0xFFFFFFFF - SNAPSHOT_BYTES:
        raise ValueError("Snapshot must be an aligned, bounded 32-byte allocation")
    words = [0xE92D500F,  # push {r0-r3,r12,lr}
             0xE10F3000,  # mrs r3,cpsr
             0xE92D0008]  # push {r3}
    literals = []

    def load_literal(register, value):
        literals.append((len(words), register, value))
        words.append(0)

    load_literal(1, snapshot)
    words.extend((0xE5912000, 0xE2822001, 0xE3822001, 0xE5812000))
    for index, (_, source_offset) in enumerate(FIELDS):
        words.append(halfword(0xE1D020B0, source_offset))  # ldrh r2,[r0,#src]
        words.append(halfword(0xE1C120B0, 4 + index * 2))  # strh r2,[r1,#dst]
    load_literal(2, mode_field)
    words.extend((0xE1D220B0, halfword(0xE1C120B0, 24),
                  0xE5912000, 0xE2822001, 0xE5812000,
                  0xE8BD0008,  # pop {r3}
                  0xE128F003,  # msr cpsr_f,r3
                  0xE8BD500F))  # pop {r0-r3,r12,lr}
    load_literal(15, validator)  # tail call; original LR is retained
    for index, register, value in literals:
        displacement = (len(words) - index) * 4 - 8
        if not 0 <= displacement <= 4095:
            raise AssertionError("Literal pool is out of range")
        words[index] = 0xE59F0000 | (register << 12) | displacement
        words.append(value)
    return struct.pack(f"<{len(words)}I", *words)


class SnapshotHarness(GeometryHarness):
    def __init__(self, main, data, prog, modified=False, snapshot_hook=False):
        super().__init__(main, data, prog, modified)
        self.registers_at_validator = None
        self.observed_writes = []
        if snapshot_hook:
            if self.u32(CALLSITE) != ORIGINAL_WORD:
                raise ValueError("Unexpected original signal-validator call")
            self.uc.mem_map(SYNTHETIC_CODE, 0x1000)
            self.uc.mem_write(SYNTHETIC_CODE, original_hook(SYNTHETIC_SNAPSHOT))
            self.uc.mem_write(CALLSITE, struct.pack("<I", branch_link(CALLSITE, SYNTHETIC_CODE)))
            # Guard bytes and the unmodified tail distinguish bounds from values.
            self.uc.mem_write(SYNTHETIC_SNAPSHOT - 16, b"\xa7" * 64)
            self.uc.mem_write(SYNTHETIC_SNAPSHOT, bytes(SNAPSHOT_BYTES))
            self.uc.hook_add(UC_HOOK_MEM_WRITE, self.write_hook)

    def write_hook(self, _uc, _access, address, size, _value, _user):
        if SYNTHETIC_SNAPSHOT - 16 <= address < SYNTHETIC_SNAPSHOT + 48:
            self.observed_writes.append((address - SYNTHETIC_SNAPSHOT, size))

    def hook(self, uc, address, size, user):
        if self.capture_signal and address == VALIDATOR:
            self.registers_at_validator = [uc.reg_read(register) for register in REGISTERS]
        super().hook(uc, address, size, user)

    def read_snapshot(self):
        raw = bytes(self.uc.mem_read(SYNTHETIC_SNAPSHOT, SNAPSHOT_BYTES))
        sequence, = struct.unpack_from("<I", raw)
        if not sequence or sequence & 1:
            raise AssertionError("Snapshot is not a completed even sequence")
        values = struct.unpack_from("<11H", raw, 4)
        if any(not 0 <= address <= 24 or address + size > 26
               for address, size in self.observed_writes):
            raise AssertionError("Hook wrote outside its bounded named fields")
        if raw[26:] != bytes(6):
            raise AssertionError("Hook modified reserved tail bytes")
        if bytes(self.uc.mem_read(SYNTHETIC_SNAPSHOT - 16, 16)) != b"\xa7" * 16:
            raise AssertionError("Snapshot underflow")
        if bytes(self.uc.mem_read(SYNTHETIC_SNAPSHOT + 32, 16)) != b"\xa7" * 16:
            raise AssertionError("Snapshot overflow")
        return {"sequence": sequence,
                **dict(zip([name for name, _ in FIELDS] + ["active_mode"], values))}


def probe(main, data, prog):
    cases = []
    for modified, height in ((False, 720), (True, 960)):
        baseline = SnapshotHarness(main, data, prog, modified)
        observed = SnapshotHarness(main, data, prog, modified, snapshot_hook=True)
        for mode in (13, 14, 23, 24):
            for flag in (0, 1):
                old = baseline.signal_bounds(1280, height, mode, flag)
                new = observed.signal_bounds(1280, height, mode, flag)
                if old != new or baseline.validator_blob != observed.validator_blob:
                    raise AssertionError("Observation changed the native descriptor")
                if baseline.registers_at_validator != observed.registers_at_validator:
                    raise AssertionError("Observation changed entry registers or CPSR")
                snapshot = observed.read_snapshot()
                expected = {name: struct.unpack_from("<H", observed.validator_blob, offset)[0]
                            for name, offset in FIELDS}
                expected["active_mode"] = mode
                if any(snapshot[key] != value for key, value in expected.items()):
                    raise AssertionError("Snapshot does not match the native descriptor")
                cases.append({"geometry_candidate": modified, "mode": mode,
                              "capability_query_stub": flag, "snapshot": snapshot,
                              "all_registers_and_cpsr_preserved": True,
                              "native_descriptor_unchanged": True,
                              "snapshot_writes_bounded_to_26_bytes": True})
    return {"scope": "original passive geometry observation hook, emulator allocation only",
            "cases": cases, "case_count": len(cases),
            "input_section_sha256": {"main": hashlib.sha256(main).hexdigest(),
                                     "data": hashlib.sha256(data).hexdigest(),
                                     "prog": hashlib.sha256(prog).hexdigest()},
            "callsite": hex(CALLSITE), "expected_original_instruction": "93f103eb",
            "original_target": hex(VALIDATOR),
            "code_bytes": len(original_hook(SYNTHETIC_SNAPSHOT)),
            "emulator_code_sha256": hashlib.sha256(original_hook(SYNTHETIC_SNAPSHOT)).hexdigest(),
            "emulator_code_address": hex(SYNTHETIC_CODE),
            "emulator_snapshot_address": hex(SYNTHETIC_SNAPSHOT),
            "snapshot_allocation_bytes": SNAPSHOT_BYTES,
            "source_fields": [{"name": name, "descriptor_offset": hex(offset)}
                              for name, offset in FIELDS],
            "mode_field_address": hex(MODE_FIELD),
            "integration_requirement": "verified executable allocation reachable by BL plus owned initialized writable RAM",
            "camera_installation_journal_produced": False,
            "hardware_observation_verified": False,
            "sensor_readout_or_native_open_gate_proven": False,
            "external_inputs": ["capability getter CE0E0 stub0/1",
                                "MMIO output status30190004 set0",
                                "synthetic recorder and image-state pointers"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("main", "data", "prog"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    output = json.dumps(probe(args.main.read_bytes(), args.data.read_bytes(), args.prog.read_bytes()), indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
