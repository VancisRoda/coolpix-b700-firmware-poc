"""Execute stock AEB/Multiple-exposure SDK setters through their real returns.

Uses the caller's official image and explicitly initialized synthetic GUI RAM.
No instruction stubs, camera access, firmware patching or capture arbitration.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP)

from aeb_gui_availability_lab import CALLEE_SAVED
from menu_runtime_ui_lab import RETURN, resource_text, ui_arm
from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK
from runtime_sections import extract_sections


STATE = 0xC1C005FC
CONFIG = 0xC1C10040
MULTIPLE_FLAG = 0xC1C0D28B
CONTINUOUS_NV = 0xC1CECC39
PACKED_AEB = 0xC1CFBC5C
MULTIPLE_SETTER = 0xECF40
AEB_SETTER = 0xEE274
CONTINUOUS_SETTER = 0xEE390
CONTINUOUS_CHOICES = {5: 0, 2: 1, 3: 2, 6: 3}


def fixture(main: bytes, data: bytes, choice: int, *, continuous: int = 2,
            stage_flag: int = 1, multiple: int = 0):
    uc = ui_arm(main, data)
    fields = {STATE + 0x99: choice, STATE + 0xA8: 1, CONFIG + 5: 2,
              0xC1C0D2C0: 1, STATE + 0xA3: continuous,
              CONTINUOUS_NV: continuous, CONFIG + 0x18: 1,
              STATE + 0xBC: 3, STATE + 0xBD: 3,
              CONFIG + 0x17: 2, CONFIG + 0x19: stage_flag,
              MULTIPLE_FLAG: multiple}
    for address, value in fields.items():
        uc.mem_write(address, bytes([value]))
    uc.mem_write(PACKED_AEB, struct.pack("<I", 0x1357241F | 0x60))
    saved = {reg: 0xA0A00000 + index for index, reg in enumerate(CALLEE_SAVED)}
    for reg, value in saved.items():
        uc.reg_write(reg, value)
    return uc, saved


def invoke(uc, address: int, saved: dict, r0: int = 0) -> int:
    uc.reg_write(UC_ARM_REG_R0, r0)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(address, RETURN, count=100_000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN or uc.reg_read(UC_ARM_REG_SP) != STACK:
        raise AssertionError("Native setter/getter failed to return with its original SP")
    if any(uc.reg_read(reg) != value for reg, value in saved.items()):
        raise AssertionError("Native setter/getter changed a callee-saved register")
    return uc.reg_read(UC_ARM_REG_R0)


def snapshot(uc, saved: dict) -> dict:
    return {"native_aeb_choice": invoke(uc, 0x140448, saved),
            "native_continuous_choice": invoke(uc, 0xE81CC, saved),
            "aeb_enabled": uc.mem_read(CONFIG + 0x18, 1)[0],
            "aeb_shot_count": uc.mem_read(STATE + 0xBC, 1)[0],
            "aeb_spacing": uc.mem_read(STATE + 0xBD, 1)[0],
            "aeb_frame_index": uc.mem_read(CONFIG + 0x17, 1)[0],
            "multiple_exposure_flag": uc.mem_read(MULTIPLE_FLAG, 1)[0],
            "continuous_internal_code": uc.mem_read(STATE + 0xA3, 1)[0],
            "continuous_nv_code": uc.mem_read(CONTINUOUS_NV, 1)[0],
            "application_word_1c": int.from_bytes(uc.mem_read(STATE + 0x1C, 4), "little"),
            "packed_aeb_word": hex(int.from_bytes(uc.mem_read(PACKED_AEB, 4), "little"))}


def aeb_complete(main: bytes, data: bytes, choice: int, continuous: int,
                 stage_flag: int) -> dict:
    uc, saved = fixture(main, data, choice, continuous=continuous, stage_flag=stage_flag)
    invoke(uc, AEB_SETTER, saved)
    result = snapshot(uc, saved)
    if result["native_aeb_choice"] != choice:
        raise AssertionError("Complete AEB setter did not yield its selected native getter value")
    if result["aeb_enabled"] != int(choice != 0) or result["multiple_exposure_flag"] != 0:
        raise AssertionError("AEB or multiple-exposure flags differ from the expected valid fixture")
    if (result["continuous_internal_code"], result["continuous_nv_code"],
            result["native_continuous_choice"]) != (continuous, continuous, CONTINUOUS_CHOICES[continuous]):
        raise AssertionError("Stock AEB setter unexpectedly changed retained Continuous selection")
    if result["aeb_frame_index"] != 0:
        raise AssertionError("Stock AEB setter did not reset its frame index")
    return {"input_aeb_choice": choice, "input_continuous_code": continuous,
            "input_stage_flag": stage_flag, "output": result,
            "complete_native_return_and_register_preservation": True}


def multiple_complete(main: bytes, data: bytes, choice: int, aeb_spacing: int) -> dict:
    uc, saved = fixture(main, data, choice)
    uc.mem_write(STATE + 0xBD, bytes([aeb_spacing]))
    uc.mem_write(PACKED_AEB, struct.pack("<I", 0x1357241F | (aeb_spacing << 5)))
    invoke(uc, MULTIPLE_SETTER, saved)
    result = snapshot(uc, saved)
    if result["multiple_exposure_flag"] != int(choice == 0):
        raise AssertionError("Native Multiple-exposure setter flag differs")
    if result["native_aeb_choice"] != (0 if choice == 0 else aeb_spacing):
        raise AssertionError("Multiple-exposure activation did not disable the existing AEB setting")
    return {"input_multiple_choice": choice, "input_aeb_spacing": aeb_spacing,
            "output": result, "complete_native_return_and_register_preservation": True}


def continuous_complete(main: bytes, data: bytes, choice: int) -> dict:
    uc, saved = fixture(main, data, choice, continuous=5)
    invoke(uc, CONTINUOUS_SETTER, saved)
    result = snapshot(uc, saved)
    if result["native_continuous_choice"] != choice or result["native_aeb_choice"] != 3:
        raise AssertionError("Native stored-state observation differs")
    return {"input_continuous_choice": choice, "output": result,
            "complete_native_return_and_register_preservation": True}


def multiple_binding(main: bytes, data: bytes) -> dict:
    uc, saved = fixture(main, data, 0)
    binding = invoke(uc, 0xE4A1C, saved, 0x126)
    words = struct.unpack("<6I", bytes(uc.mem_read(binding, 24)))
    if words != (0x126, 0x1D6AD0, MULTIPLE_SETTER, 0x1EF0D4, 0, 0):
        raise AssertionError("Multiple-exposure SDK binding differs")
    descriptor = invoke(uc, 0x1EFDB0, saved, 0x1A)
    resource_id = struct.unpack("<I", bytes(uc.mem_read(descriptor + 36, 4)))[0]
    text = resource_text(main, data, resource_id)
    if descriptor != 0x75B440 or resource_id != 0xEA or text["text"] != "Multiple exposure mode":
        raise AssertionError("Native resource does not identify the expected feature")
    return {"sdk_binding_address": hex(binding), "sdk_property": "0x126",
            "sdk_setter": hex(MULTIPLE_SETTER), "gui_descriptor": hex(descriptor),
            "resource_id": hex(resource_id), "native_english_title": text["text"],
            "state_flag": hex(MULTIPLE_FLAG), "active_flag": 1,
            "activation_calls_native_aeb_disable": True}


def run(main: bytes) -> dict:
    if hashlib.sha256(main).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(main)
    data = sections["data"]
    aeb = [aeb_complete(main, data, choice, continuous, stage)
           for choice in range(4) for continuous in CONTINUOUS_CHOICES for stage in (0, 1)]
    multiple = [multiple_complete(main, data, choice, spacing)
                for choice in (0, 1) for spacing in (1, 2, 3)]
    continuous = [continuous_complete(main, data, choice) for choice in range(4)]
    return {"scope": "complete native SDK setters and getters in an explicit synthetic GUI RAM fixture; no physical capture test",
            "input_main_sha256": MAIN_SHA256, "emulated_cpu": "ARM926",
            "instruction_or_external_call_stubs": False,
            "aeb_setter": hex(AEB_SETTER), "multiple_setter": hex(MULTIPLE_SETTER),
            "continuous_setter": hex(CONTINUOUS_SETTER),
            "multiple_exposure_binding": multiple_binding(main, data),
            "aeb_complete_results": aeb, "multiple_complete_results": multiple,
            "continuous_stored_state_results": continuous,
            "valid_gui_fixture": {"program_active_byte": "0xc1c006a4=1",
                                  "dial_index_byte": "0xc1c10045=2 (P)",
                                  "smile_off_byte": "0xc1c0d2c0=1",
                                  "self_timer_byte": "state+0x9d=0",
                                  "picture_control": "initialized zero / Standard",
                                  "other_ram": "zero except retained AEB/Continuous fields listed by each case"},
            "manual_review": {"source_url": "https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=96",
                              "locator": "printed82 / PDF96, visual inspection of table columns",
                              "monochrome_row_explicitly_restricts_aeb": True,
                              "self_and_smile_timer_rows_explicitly_restrict_aeb": True,
                              "manual_does_not_specify_which_retained_setting_is_reset": True},
            "conclusions": ["The complete stock AEB SDK tail can return in the stated GUI fixture without stubs.",
                            "The native Multiple-exposure activation path disables an existing AEB setting.",
                            "Stored Continuous selection remains present alongside AEB in these direct SDK fixtures.",
                            "Stored-state coexistence does not prove simultaneous capture operation; GUI availability and capture arbitration are separate.",
                            "A new Fn path should preserve the stock GUI predicate and reuse the complete stock SDK setter."],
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
    print(json.dumps({"aeb_cases": len(report["aeb_complete_results"]),
                      "multiple_cases": len(report["multiple_complete_results"]),
                      "continuous_cases": len(report["continuous_stored_state_results"]),
                      "all_returned_without_stubs": True}))


if __name__ == "__main__":
    main()
