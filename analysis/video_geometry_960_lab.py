"""Offline 1280x960 encoded-geometry experiment; no native-FOV claim.

Reuse internal geometry preset 203 for a 1280x960 encoder/output request and
route movie-format code 5 to it. The raw input/crop window and physical sensor
readout are separate questions. This module has no camera interface.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

from video_runtime_context_lab import ContextHarness, SCRATCH, STACK, RETURN
from video_mode_scan import MAIN_BASE, MAIN_SHA256


FORMAT_STATE = 0xC1C10040
MOVIE_STATE = 0xC1C005FC
RECORDER = SCRATCH + 0x2000
OUTPUT = SCRATCH + 0x4000
IMAGE_STATE = SCRATCH + 0x6000
PATCHES = (
    (0x007469A1, bytes.fromhex("3f"), bytes.fromhex("cb")),
    (0x004027C8, bytes.fromhex("5a7ea0e3"), bytes.fromhex("057ca0e3")),
    (0x004027CC, bytes.fromhex("0760a0e1"), bytes.fromhex("0f6da0e3")),
)
CANDIDATE_SHA256 = "d703cb2b9add029746aa479cf5e0a8642c65cbf5fb4496770313b6778fa6da44"


class GeometryHarness(ContextHarness):
    def __init__(self, main, data, prog, modified=False, candidate_main=None):
        super().__init__(main, data, prog)
        for address, expected, replacement in PATCHES:
            actual = bytes(self.uc.mem_read(address, len(expected)))
            if actual != expected:
                raise AssertionError(f"Unexpected instruction/data at {address:#x}: {actual.hex()}")
            if modified:
                self.uc.mem_write(address, replacement)
        if candidate_main is not None:
            expected = bytearray(main)
            for address, old, new in PATCHES:
                expected[address - MAIN_BASE:address - MAIN_BASE + len(old)] = new
            if bytes(expected) != candidate_main:
                raise ValueError("Candidate main differs from the pinned geometry-only experiment")
            self.uc.mem_write(MAIN_BASE, candidate_main)
        self.capture_signal = False
        self.validate_prefix = False
        self.validator_blob = None
        self.validation_rejected = False
        self.movie_class_flag = 1
        self.uc.hook_add(UC_HOOK_CODE, self.hook)
        # Explicit synthetic output-status register input, used by the builder.
        self.uc.mem_map(0x30190000, 0x1000)

    def hook(self, uc, address, _size, _user):
        if self.capture_signal and address == 0x000CE0E0:
            # Camera capability query is an explicit input to these two cases.
            uc.reg_write(UC_ARM_REG_R0, self.movie_class_flag)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif self.capture_signal and address == 0x004F89D8:
            self.validator_blob = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 0xA0))
            uc.emu_stop()
        elif self.validate_prefix and address == 0x004F8EE4:
            self.validation_rejected = True
            uc.emu_stop()

    def write32(self, address, value):
        self.uc.mem_write(address, struct.pack("<I", value))

    def run_slice(self, start, stop):
        self.uc.emu_start(start, stop, count=100000)
        if self.uc.reg_read(UC_ARM_REG_PC) != stop:
            raise RuntimeError(f"Slice did not reach {stop:#x}")

    def format_profile(self, selection=2):
        self.uc.mem_write(FORMAT_STATE, bytes(0x100))
        self.write32(FORMAT_STATE + 8, 1)  # Stock 30p rate-code input.
        self.uc.mem_write(FORMAT_STATE + 0x30, bytes([selection]))
        self.uc.reg_write(UC_ARM_REG_R4, MOVIE_STATE)
        self.uc.reg_write(UC_ARM_REG_R6, 0)
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.run_slice(0x0014A5E4, 0x0014A600)
        primary, rate_query_profile = self.u32(MOVIE_STATE + 8), self.u32(MOVIE_STATE + 0x38)
        if primary != rate_query_profile:
            raise AssertionError("Recording profile state copies disagree")
        return primary

    def recorder_geometry(self, profile):
        self.uc.mem_write(RECORDER, bytes(0x300))
        self.write32(RECORDER + 0x10, 1)
        self.write32(RECORDER + 0x3C, profile)
        self.write32(RECORDER + 0x44, profile)
        self.write32(RECORDER + 0x28, 1)
        self.write32(RECORDER + 0x2C, 1)
        self.call(0x00402718, RECORDER)
        width, height = struct.unpack("<HH", self.uc.mem_read(RECORDER + 0x58, 4))
        self.uc.mem_write(OUTPUT, bytes(0x100))
        self.call(0x003FD13C, OUTPUT, RECORDER)
        buffer_width, buffer_height = struct.unpack("<HH", self.uc.mem_read(OUTPUT + 12, 4))
        if [width, height] != [buffer_width, buffer_height]:
            raise AssertionError("Recorder geometry and frame descriptor disagree")
        return {"profile": profile, "recorder_geometry": [width, height],
                "frame_descriptor_geometry": [buffer_width, buffer_height]}

    def frame_layout(self, width, height):
        self.uc.mem_write(OUTPUT, bytes(0x400))
        self.call(0x003F6D6C, OUTPUT, width, height)
        frames = []
        for index in range(4):
            address = OUTPUT + index * 96
            dimensions = [self.u32(address + 12), self.u32(address + 16)]
            if dimensions != [width, height]:
                raise AssertionError("One of the four frame layouts has stale dimensions")
            frames.append({"frame_index": index, "geometry": dimensions,
                           "horizontal_padding": self.u32(address + 0x24)})
        return {"frames": frames, "actual_pixel_pool_capacity_measured": False}

    def crop(self, width, height, mode=23, flag=1):
        self.uc.mem_write(OUTPUT, bytes(0x100))
        self.uc.mem_write(IMAGE_STATE, bytes(0x2000))
        self.write32(0xC1C48A00, IMAGE_STATE)
        self.uc.mem_write(IMAGE_STATE + 0x1F30, struct.pack("<H", width))
        self.uc.mem_write(STACK, struct.pack("<II", mode, 0))
        self.call(0x003FBFAC, OUTPUT, width, height, flag)
        return {"mode_id": mode, "class_flag_argument": flag,
                "requested_geometry": [width, height],
                "crop_block_halfwords": list(struct.unpack("<12H", self.uc.mem_read(OUTPUT, 24)))}

    def signal_bounds(self, width, height, mode=23, flag=1):
        self.uc.mem_write(IMAGE_STATE, bytes(0x2000))
        self.write32(0xC1C48A00, IMAGE_STATE)
        self.uc.mem_write(IMAGE_STATE + 0x1F30, struct.pack("<H", width))
        self.uc.mem_write(0xC1D29604, struct.pack("<H", mode))
        self.write32(0xC1D29314, 0x000CE0C8)
        service = SCRATCH + 0x8000
        self.uc.mem_write(service, bytes(0x100))
        self.write32(self.u32(0x0041D0C4), service)
        self.write32(service + 8, RECORDER)
        self.uc.mem_write(STACK, bytes(16))
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN)
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3),
                              (width, height, 0, 0)):
            self.uc.reg_write(reg, value)
        self.movie_class_flag = flag
        self.validator_blob = None
        self.capture_signal = True
        try:
            self.uc.emu_start(0x003FC200, RETURN, count=100000)
        finally:
            self.capture_signal = False
        if self.validator_blob is None:
            raise AssertionError("Signal builder did not reach geometry validation")
        blob = self.validator_blob
        self.uc.mem_write(OUTPUT, blob)
        self.uc.reg_write(UC_ARM_REG_R0, OUTPUT)
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN)
        self.validation_rejected = False
        self.validate_prefix = True
        try:
            self.run_slice(0x004F89D8, 0x004F8AA8)
        finally:
            self.validate_prefix = False
        if self.validation_rejected:
            raise AssertionError("Signal bounds reject this geometry")
        half = lambda offset: struct.unpack_from("<H", blob, offset)[0]
        requested = [half(0x64), half(0x66)]
        crop_destination = [half(0x68), half(0x6A)]
        source_frame = [half(0x76), half(0x78)]
        source_window = [half(0x7A), half(0x7C)]
        source_offset = [half(0x7E), half(0x80)]
        if requested != [width, height] or crop_destination != [width, height]:
            raise AssertionError("Signal and recorder destination dimensions disagree")
        if any(offset + size > frame for offset, size, frame in zip(source_offset, source_window, source_frame)):
            raise AssertionError("Source crop exceeds source frame")
        return {"mode_id": mode, "capability_query_0x000ce0e0_stub": flag,
                "synthetic_output_status_register_0x30190004": 0,
                "requested_output": requested, "crop_destination": crop_destination,
                "source_frame": source_frame, "source_window": source_window,
                "source_window_offset": source_offset,
                "original_signal_bounds_prefix_passed": True,
                "full_scaler_register_setup_emulated": False}


def probe(main, data, prog, candidate_main=None):
    if hashlib.sha256(main).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    result = []
    profiles = []
    for modified in (False, True):
        h = GeometryHarness(main, data, prog, modified,
                            candidate_main if modified else None)
        profile = h.format_profile()
        geometry = h.recorder_geometry(profile)
        width, height = geometry["recorder_geometry"]
        rate_code = h.call(0x0014C3EC)
        rate_value = h.call(0x00402400, rate_code)
        result.append({"modified": modified, **geometry,
                       "rate_code": rate_code, "scaled_rate_value": rate_value,
                       "frame_layout": h.frame_layout(width, height),
                       "crop": h.crop(width, height),
                       "signal_bounds": [h.signal_bounds(width, height, mode, flag)
                                         for mode in (13, 14, 23, 24) for flag in (0, 1)]})
        profile_cases = []
        for selection in range(2, 9):
            selected_profile = h.format_profile(selection)
            profile_cases.append({"selection": selection,
                                  **h.recorder_geometry(selected_profile)})
        profiles.append(profile_cases)
    if result[0]["recorder_geometry"] != [1280, 720] or result[1]["recorder_geometry"] != [1280, 960]:
        raise AssertionError("The coordinated profile/decoder change did not produce the expected output geometry")
    if (result[0]["rate_code"], result[0]["scaled_rate_value"]) != (1, 2997):
        raise AssertionError("Unexpected original 30p timebase conversion")
    if (result[1]["rate_code"], result[1]["scaled_rate_value"]) != (1, 2997):
        raise AssertionError("The timebase conversion changed")
    for old, new in zip(*profiles):
        if old["selection"] != 2 and old != new:
            raise AssertionError("Another tested stock format profile unexpectedly changed")
    return {"scope": "offline encoder/output geometry diagnostic; no camera access",
            "main_sha256": MAIN_SHA256,
            "actual_candidate_file_executed": candidate_main is not None,
            "candidate_sha256": CANDIDATE_SHA256 if candidate_main is not None else None,
            "cases": result, "stock_format_profile_comparison": {"original": profiles[0], "proposed": profiles[1]},
            "physical_encoding_verified": False,
            "actual_pixel_pool_capacity_measured": False,
            "native_open_gate_or_wider_fov_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--prog", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--candidate", type=Path, help="Optional exact pinned geometry-only update file to decode and execute")
    args = parser.parse_args()
    candidate_main = None
    if args.candidate:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from b700poc.container import decode, records
        candidate = args.candidate.read_bytes()
        if hashlib.sha256(candidate).hexdigest() != CANDIDATE_SHA256:
            parser.error("Candidate is not the exact pinned geometry-only update")
        candidate_main = records(decode(candidate))[0][0].payload
    output = json.dumps(probe(args.main.read_bytes(), args.data.read_bytes(), args.prog.read_bytes(), candidate_main), indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
