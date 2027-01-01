"""Execute B700 V1.6 relocated LCD/EVF context initialization offline.

Inputs are the exact official main payload and its ordinarily decompressed
initialized .data and .prog sections. Nothing accesses a camera. Initialization
alone is not the active context of a recorded movie.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR,
                               UC_ARM_REG_PC)

from video_mode_scan import MAIN_BASE, MAIN_SHA256, scan


DATA_BASE = 0xC0CEB800
PROG_BASE = 0xC10D1800
DATA_SHA256 = "bbdf8031b42c66ed15076b3f952712af36c6e315f598adcab8e9f1c8989b24d4"
PROG_SHA256 = "891bec45b482b28970c689ea0e4f64bc946724e731990f2f3c732e3a5f01a145"
SCRATCH = 0x20000000
STACK = SCRATCH + 0xF000
RETURN = SCRATCH + 0xFFFC
REGISTRY = 0xC1D386FC


class ContextHarness:
    def __init__(self, main: bytes, data: bytes, prog: bytes):
        for raw, expected in ((main, MAIN_SHA256), (data, DATA_SHA256), (prog, PROG_SHA256)):
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("Input is not an exact official V1.6 section")
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.uc.mem_map(MAIN_BASE, (len(main) + 4095) & ~4095)
        self.uc.mem_write(MAIN_BASE, main)
        self.uc.mem_map(0xC0000000, 0x02000000)
        self.uc.mem_write(DATA_BASE, data)
        self.uc.mem_write(PROG_BASE, prog)
        self.uc.mem_map(SCRATCH, 0x10000)

    def u32(self, address):
        return struct.unpack("<I", self.uc.mem_read(address, 4))[0]

    def call(self, address, *args):
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN)
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.uc.reg_write(reg, value)
        self.uc.emu_start(address, RETURN, count=100000)
        if self.uc.reg_read(UC_ARM_REG_PC) != RETURN:
            raise RuntimeError(f"Function {address:#x} did not return")
        return self.uc.reg_read(UC_ARM_REG_R0)

    def output_config(self, mode_id, phase, context):
        self.uc.mem_write(SCRATCH + 0x100, struct.pack("<H", mode_id))
        self.uc.mem_write(SCRATCH + 0x200, bytes(40))
        result = self.call(0x004F6A70, SCRATCH + 0x100, SCRATCH + 0x200, phase, context)
        if result != 0:
            raise RuntimeError(f"Output configuration selector returned {result:#x}")
        return list(struct.unpack("<8I", self.uc.mem_read(SCRATCH + 0x200, 32)))


def probe(main: bytes, data: bytes, prog: bytes) -> dict:
    h = ContextHarness(main, data, prog)
    h.call(0x004F4DD0)  # Original flash veneer -> actual relocated initializer.
    count = h.u32(REGISTRY + 12)
    if count != 2:
        raise AssertionError(f"Unexpected context registry size: {count}")
    contexts = []
    for index, context_id in enumerate((0, 16)):
        record = h.u32(REGISTRY + index * 4)
        if h.u32(record) != context_id:
            raise AssertionError("Unexpected registered context ID")
        actual = h.call(0x004F4DD8, context_id)
        if actual != h.u32(record + 0x14):
            raise AssertionError("Veneer does not return the expected context")
        name_address = h.u32(record + 8)
        name = bytes(h.uc.mem_read(name_address, 64)).split(b"\0", 1)[0].decode("ascii")
        expected_name = "JDI_30_92RGBW_LCD" if context_id == 0 else "CFM_02_VGA_EVF"
        if name != expected_name:
            raise AssertionError("Unexpected LCD/EVF context name")
        contexts.append({"context_id": context_id, "device_name": name,
                         "registry_record": hex(record),
                         "display_associated_context": hex(actual),
                         "fallback_height_field_0x38": h.u32(actual + 0x38),
                         "fallback_width_field_0x3c": h.u32(actual + 0x3C),
                         "configuration_table_pointer_0x28": hex(h.u32(actual + 0x28)),
                         "geometry_source_pointer_0x48": hex(h.u32(actual + 0x48))})
    modes = scan(main)
    outputs = []
    for mode_id in (1, 5, 6, 13, 14, 23, 24, 32):
        width = h.call(0x004F80DC, mode_id)
        height = h.call(0x004F813C, mode_id)
        flags = modes[mode_id]["descriptor_bytes"]
        context_id = 0 if flags[0] else 16 if flags[3] else None
        context = h.call(0x004F4DD8, context_id) if context_id is not None else 0
        configs = [h.output_config(mode_id, phase, context) for phase in (0, 1)]
        outputs.append({"mode_id": mode_id,
                        "static_geometry": [modes[mode_id]["width"], modes[mode_id]["height"]],
                        "initialized_context_geometry": [width, height],
                        "context_id_for_descriptor_flags": context_id,
                        "initialized_output_phase_words": configs})
    return {"scope": "offline LCD/EVF-associated .data/.prog initialization and context veneers; no sensor startup",
            "main_sha256": MAIN_SHA256, "data_sha256": DATA_SHA256,
            "prog_sha256": PROG_SHA256, "registry_count_after_initializer": count,
            "initialized_contexts": contexts, "geometry_selector_cases": outputs,
            "context_role_correction": "Record names identify LCD and EVF; these are not established sensor readout configurations",
            "runtime_context_during_recording_observed": False,
            "sensor_register_configuration_validated": False,
            "open_gate_implemented": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--prog", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    output = json.dumps(probe(args.main.read_bytes(), args.data.read_bytes(), args.prog.read_bytes()), indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
