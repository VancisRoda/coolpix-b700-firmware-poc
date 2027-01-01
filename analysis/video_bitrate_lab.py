"""Trace the B700 V1.6 nominal movie rate through selected original ARM slices.

Only a caller-supplied, exact official decoded main.payload is accepted. This
program has no camera interface. Synthetic state selects each stock movie-format
code; one unrelated scene-mode query is stubbed explicitly. The 4K hypothesis is
supported by the format's geometry-preset byte and the recorder geometry case,
not by a running camera memory read. Captured video is still required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R11, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_SP)

from video_mode_scan import MAIN_BASE, MAIN_SHA256


RATE_LITERAL = 0x0014AB18
STOCK_RATE = 76000
PROPOSED_RATE = 95000
FORMAT_STATE = 0xC1C10040
HS_STATE = 0xC1C0D2A4
QUALITY_STATE = 0xC1C005FC
SPECIAL_RATE_STATE = 0xC1C16BB4
SCRATCH = 0x20000000
STACK = SCRATCH + 0x1F000
RETURN = SCRATCH + 0x1FFFC
INPUT = SCRATCH + 0x1000
RECORDER = SCRATCH + 0x2000
ENCODER = SCRATCH + 0x3000
FORMAT_FUNCTION = 0x00148DC0
RATE_FUNCTION = 0x0014A694
QUALITY_FUNCTION = 0x0014A7AC


def u32(image: bytes, address: int) -> int:
    return struct.unpack_from("<I", image, address - MAIN_BASE)[0]


def literal_users(image: bytes, target: int) -> list[str]:
    """Find aligned ARM immediate PC-relative LDRs, not arbitrary byte matches."""
    found = []
    for offset in range(0, len(image) - 3, 4):
        word = struct.unpack_from("<I", image, offset)[0]
        if word & 0x0F7F0000 != 0x051F0000:
            continue
        displacement = word & 0xFFF
        address = MAIN_BASE + offset + 8
        address += displacement if word & 0x800000 else -displacement
        if address == target:
            found.append(f"0x{MAIN_BASE + offset:08x}")
    return found


class Harness:
    def __init__(self, image: bytes):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.uc.mem_map(MAIN_BASE, (len(image) + 4095) & ~4095)
        self.uc.mem_write(MAIN_BASE, image)
        self.uc.mem_map(0xC1000000, 0x01000000)
        self.uc.mem_map(SCRATCH, 0x20000)
        self.rate_seen = None
        self.scene_predicate = 0
        self.uc.hook_add(UC_HOOK_CODE, self.hook)

    def hook(self, uc, address, _size, _user):
        if address == 0x001BF9FC:
            # Scene-mode predicate: zero preserves the region branch being tested.
            uc.reg_write(UC_ARM_REG_R0, self.scene_predicate)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif address == 0x005CEA20:
            self.rate_seen = uc.reg_read(UC_ARM_REG_R0)
            uc.emu_stop()  # Do not emulate register writes beyond the rate handoff.

    def write32(self, address: int, value: int):
        self.uc.mem_write(address, struct.pack("<I", value))

    def read32(self, address: int) -> int:
        return struct.unpack("<I", self.uc.mem_read(address, 4))[0]

    def state(self, selected: int, region: int):
        self.uc.mem_write(HS_STATE, bytes(32))
        self.uc.mem_write(HS_STATE + 0x10, bytes([region]))
        self.uc.mem_write(FORMAT_STATE, bytes(0x100))
        self.uc.mem_write(FORMAT_STATE + 0x30, bytes([selected]))
        self.write32(SPECIAL_RATE_STATE, 0)
        self.write32(QUALITY_STATE + 0x30, 100)
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN)

    def run(self, start: int, stop: int = RETURN):
        self.uc.emu_start(start, stop, count=100000)
        if self.uc.reg_read(UC_ARM_REG_PC) != stop:
            raise RuntimeError(f"ARM slice did not reach {stop:#x}")

    def selected_rate(self, selected: int, region: int, quality_request: int,
                      scene_predicate: int = 0) -> dict:
        self.state(selected, region)
        self.scene_predicate = scene_predicate
        self.run(FORMAT_FUNCTION)
        format_code = self.uc.reg_read(UC_ARM_REG_R0)
        self.uc.reg_write(UC_ARM_REG_R1, quality_request)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN)
        self.run(RATE_FUNCTION)
        rate = self.uc.reg_read(UC_ARM_REG_R0)
        profile = None
        if format_code <= 6:
            profile_pointer = self.read32(0x001490EC)
            profile = self.uc.mem_read(profile_pointer + format_code, 1)[0]
        return {"standard_selection_byte": selected, "region_flag": region,
                "scene_predicate_stub_return": scene_predicate,
                "quality_request_argument": quality_request,
                "format_code": format_code, "geometry_preset_byte": profile,
                "nominal_rate_kbit_s": rate}

    def pipeline(self, region: int) -> dict:
        self.state(8, region)
        self.scene_predicate = 0
        self.uc.mem_write(INPUT, bytes(0x200))
        self.uc.mem_write(RECORDER, bytes(0x200))
        self.uc.mem_write(ENCODER, bytes(0x200))
        self.uc.reg_write(UC_ARM_REG_R4, INPUT)
        self.uc.reg_write(UC_ARM_REG_R5, QUALITY_STATE)
        self.uc.reg_write(UC_ARM_REG_R11, 1)
        self.run(0x001AACD8, 0x001AACE8)
        source_rate = self.read32(INPUT + 0xCC)
        self.uc.reg_write(UC_ARM_REG_R7, INPUT)
        self.uc.reg_write(UC_ARM_REG_R4, RECORDER)
        self.run(0x00402E20, 0x00402E28)
        recorder_rate = self.read32(RECORDER + 0x30)
        self.uc.reg_write(UC_ARM_REG_R6, RECORDER)
        self.run(0x003FD8E4, 0x003FD8EC)
        encoder_rate = self.read32(STACK + 0x4C)
        self.uc.reg_write(UC_ARM_REG_R7, RECORDER)
        self.uc.reg_write(UC_ARM_REG_R5, INPUT)
        self.run(0x00402B10, 0x00402B30)
        mux_pointer = self.read32(0x00402D18)
        mux_bytes_s = self.read32(mux_pointer + 4)
        self.write32(ENCODER, 30000)
        self.write32(ENCODER + 4, 30000)
        self.write32(ENCODER + 8, encoder_rate)
        self.uc.mem_write(ENCODER + 0x10, struct.pack("<HH", 3840, 2160))
        self.uc.reg_write(UC_ARM_REG_R0, 8)
        self.uc.reg_write(UC_ARM_REG_R1, ENCODER)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN)
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.rate_seen = None
        self.uc.emu_start(0x005CE6CC, RETURN, count=100000)
        if self.rate_seen is None:
            raise RuntimeError("Did not observe the encoder rate handoff")
        if not source_rate == recorder_rate == encoder_rate:
            raise AssertionError("Rate changed across the traced structure copies")
        if mux_bytes_s != source_rate * 1000 // 8:
            raise AssertionError("Unexpected mux rate conversion")
        if self.rate_seen != source_rate * 96 // 100:
            raise AssertionError("Unexpected 4K encoder adjustment")
        return {"region_flag": region, "quality_percentage": 100,
                "input_rate_kbit_s": source_rate,
                "recorder_rate_kbit_s": recorder_rate,
                "encoder_structure_rate_kbit_s": encoder_rate,
                "mux_video_bytes_per_s": mux_bytes_s,
                "argument_to_encoder_rate_setter_kbit_s": self.rate_seen,
                "encoder_width_test": 3840,
                "frame_timebase_test": [30000, 30000]}

    def geometry_preset(self, width: int, height: int) -> int:
        """Run the recorder geometry case until its preset selection joins."""
        self.state(8, 0)
        self.uc.mem_write(INPUT, bytes(0x100))
        self.write32(INPUT, width)
        self.write32(INPUT + 4, height)
        self.uc.reg_write(UC_ARM_REG_R0, INPUT)
        self.run(0x00404A00, 0x00404B48)
        return self.uc.reg_read(UC_ARM_REG_R2)


def probe(image: bytes) -> dict:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official B700 V1.6 main.payload")
    if u32(image, RATE_LITERAL) != STOCK_RATE:
        raise AssertionError("Unexpected nominal-rate literal")
    users = literal_users(image, RATE_LITERAL)
    if users != ["0x0014a7a4"]:
        raise AssertionError(f"Unexpected literal users: {users}")
    proposed = bytearray(image)
    struct.pack_into("<I", proposed, RATE_LITERAL - MAIN_BASE, PROPOSED_RATE)
    stock, patched = Harness(image), Harness(bytes(proposed))
    rows = []
    for selected in range(2, 9):
        for region in (0, 1):
            for quality_argument in (0, 1):
                for scene_predicate in (0, 1):
                    old = stock.selected_rate(selected, region, quality_argument, scene_predicate)
                    new = patched.selected_rate(selected, region, quality_argument, scene_predicate)
                    changed = old["nominal_rate_kbit_s"] != new["nominal_rate_kbit_s"]
                    intended = old["format_code"] == 0 and (region == 0 or scene_predicate == 1)
                    if changed != intended:
                        raise AssertionError(f"Unexpected rate difference: {old} / {new}")
                    rows.append({**old, "proposed_rate_kbit_s": new["nominal_rate_kbit_s"],
                                 "changed": changed})
    pipelines = [{"stock": stock.pipeline(region), "proposed": patched.pipeline(region)}
                 for region in (0, 1)]
    geometry_cases = [{"geometry": [width, height],
                       "preset_id": stock.geometry_preset(width, height)}
                      for width, height in ((3840, 2160), (1280, 720), (1280, 960))]
    if geometry_cases[0]["preset_id"] != 0xC2:
        raise AssertionError("Unexpected 4K geometry preset")
    return {"scope": "offline original ARM slices with synthetic format state; no camera write",
            "main_sha256": MAIN_SHA256, "rate_literal_address": hex(RATE_LITERAL),
            "rate_literal_loads": users, "tested_selector_cases": len(rows),
            "scene_mode_predicate_0x001bf9fc_stub_returns_tested": [0, 1],
            "selector_cases": rows, "pipeline_cases": pipelines,
            "quality_adjustment_below_100_percent_tested": False,
            "geometry_preset_cases_at_0x00404a00": geometry_cases,
            "on_camera_active_format_memory_read": False,
            "physical_recording_verified": False,
            "open_gate_implemented": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    report = probe(args.main.read_bytes())
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
