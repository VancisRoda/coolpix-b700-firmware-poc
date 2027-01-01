"""Verify the existing Nikon Fn Monochrome availability predicate.

The ordinary White-balance Fn popup uses this predicate. Its actual native
Picture Control rows establish index3=Monochrome and indices4/5=Custom1/2.
This is a reusable GUI constraint for a future AEB shortcut, not a complete
AEB availability policy and not a modification of any camera image.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

from menu_runtime_ui_lab import DATA_BASE, resource_text, ui_arm
from ptp_emulate import MAIN_SHA256, WORK_BASE
from runtime_sections import extract_sections


PICTURE_CONTROL_STATE = 0xC1C0D2CC
PICTURE_CONTROL_ROWS = 0xC1001C54
MONOCHROME_PREDICATE = 0x160384
RETURN = WORK_BASE + 0x4000


def predicate(main: bytes, data: bytes, active: int, custom1: int, custom2: int) -> int:
    uc = ui_arm(main, data)
    uc.mem_write(PICTURE_CONTROL_STATE, bytes([active, 0, 0, 0, custom1, custom2]))
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(MONOCHROME_PREDICATE, RETURN, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native Monochrome predicate did not return")
    return uc.reg_read(UC_ARM_REG_R0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    image = args.main.read_bytes()
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        parser.error("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(image)
    data = sections["data"]
    labels = []
    for index in range(6):
        packed, bitmap, resource = struct.unpack_from("<3I", data, PICTURE_CONTROL_ROWS - DATA_BASE + index * 12)
        if packed & 0xFFFF != index:
            raise AssertionError("Native Picture Control row index differs")
        labels.append({"index": index, "bitmap_resource_id": hex(bitmap),
                       "text_resource_id": hex(resource),
                       "english_text": resource_text(image, data, resource)["text"]})
    if [row["english_text"] for row in labels] != ["Standard", "Neutral", "Vivid", "Monochrome", "Custom 1", "Custom 2"]:
        raise AssertionError("Native Picture Control labels differ")
    cases = []
    for active in range(6):
        for custom1 in range(4):
            for custom2 in range(4):
                actual = predicate(image, data, active, custom1, custom2)
                expected = int(active == 3 or active == 4 and custom1 == 3 or active == 5 and custom2 == 3)
                if actual != expected:
                    raise AssertionError((active, custom1, custom2, actual))
                cases.append({"active_picture_control_index": active,
                              "custom1_base_index": custom1, "custom2_base_index": custom2,
                              "native_monochrome_unavailable": actual})
    report = {"scope": "complete existing GUI predicate in exact B700 V1.6; no candidate mutation",
              "emulated_cpu": "ARM926", "source_main_sha256": MAIN_SHA256,
              "native_predicate": hex(MONOCHROME_PREDICATE),
              "active_and_custom_state": hex(PICTURE_CONTROL_STATE),
              "stock_fn_availability_frame": 4,
              "stock_fn_availability_callback_record": "0xc10025b0",
              "actual_native_picture_control_rows": labels,
              "native_fixture_cases": cases, "external_call_stubs_used": False,
              "complete_aeb_availability_policy_proven": False,
              "hardware_tested": False}
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"native_predicate": hex(MONOCHROME_PREDICATE), "fixture_cases": len(cases),
                      "complete_aeb_availability_policy_proven": False}, indent=2))


if __name__ == "__main__":
    main()
