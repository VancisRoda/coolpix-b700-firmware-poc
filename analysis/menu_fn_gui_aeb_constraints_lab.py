"""Run the ordinary GUI AEB predicate and menu-navigation path in native ARM.

Function0x160898 is called by ordinary menu slot8 and by the AEB state packing
path before0x140448. It checks multiple-exposure, timer, auxiliary-timer,
Monochrome/custom and scene fields. Reusing this function is
preferable to borrowing the unrelated PTP500e operating-status gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

from menu_runtime_ui_lab import ui_arm
from ptp_emulate import MAIN_SHA256, WORK_BASE
from runtime_sections import extract_sections


STATE = 0xC1C005FC
PC_STATE = 0xC1C0D2CC
AUX_TIMER_STATE = 0xC1C0D2BC
TIMER_DURATION_STATE = 0xC1C0D224
AEB_PREDICATE = 0x160898
ORDINARY_MENU_NAVIGATION = 0x1D7CF0
RETURN = WORK_BASE + 0x4000


def fixture(main: bytes, data: bytes, *, dial: int = 2, operating_status: int = 0,
            timer: int = 0, short_timer: int = 0, auxiliary_off: int = 1,
            picture_control: int = 0, custom1: int = 0, custom2: int = 0,
            scene_flag: int = 0, multiple_exposure: int = 0):
    uc = ui_arm(main, data)
    uc.mem_write(STATE + 0xA8, b"\1")
    uc.mem_write(0xC1CFBCD9, b"\0")
    uc.mem_write(0xC1C10045, bytes([dial]))
    uc.mem_write(0xC1C0D330, bytes([operating_status]))
    uc.mem_write(STATE + 0x9D, bytes([timer]))
    uc.mem_write(TIMER_DURATION_STATE + 0x2B, bytes([short_timer]))
    uc.mem_write(AUX_TIMER_STATE + 4, bytes([auxiliary_off]))
    uc.mem_write(PC_STATE, bytes([picture_control, 0, 0, 0, custom1, custom2]))
    uc.mem_write(STATE + 0xB7, bytes([scene_flag]))
    uc.mem_write(TIMER_DURATION_STATE + 0x67, bytes([multiple_exposure]))
    return uc


def run(main: bytes, data: bytes, entry: int = AEB_PREDICATE, *, navigation: bool = False,
        direction: int = 1, **settings) -> dict:
    uc = fixture(main, data, **settings)
    trace = set()

    def observe(machine, address, size, user_data):
        trace.add(address)

    uc.hook_add(UC_HOOK_CODE, observe, begin=AEB_PREDICATE, end=AEB_PREDICATE)
    if navigation:
        uc.mem_write(WORK_BASE + 0x6000, b"\x08")
        uc.reg_write(UC_ARM_REG_R0, 8)
        uc.reg_write(UC_ARM_REG_R1, WORK_BASE + 0x6000)
        uc.reg_write(UC_ARM_REG_R2, direction & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(entry, RETURN, count=10000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native GUI predicate/navigation did not return")
    result = {"native_result": uc.reg_read(UC_ARM_REG_R0),
              "aeb_predicate_observed": AEB_PREDICATE in trace,
              "native_multiple_exposure_mode": uc.mem_read(TIMER_DURATION_STATE + 0x67, 1)[0]}
    if navigation:
        result["resulting_ordinary_menu_slot"] = uc.mem_read(WORK_BASE + 0x6000, 1)[0]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    main_image = args.main.read_bytes()
    if hashlib.sha256(main_image).hexdigest() != MAIN_SHA256:
        parser.error("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(main_image)
    data = sections["data"]
    conditions = [("ordinary", {}, 0), ("multiple_exposure", {"multiple_exposure": 1}, 1),
                  ("self_timer", {"timer": 1}, 1),
                  ("self_timer_nonzero", {"timer": 255}, 1),
                  ("auxiliary_timer_active", {"auxiliary_off": 0}, 1),
                  ("monochrome", {"picture_control": 3}, 1),
                  ("custom1_monochrome", {"picture_control": 4, "custom1": 3}, 1),
                  ("custom2_monochrome", {"picture_control": 5, "custom2": 3}, 1),
                  ("scene_flag_one", {"scene_flag": 1}, 1)]
    cases = []
    navigation_cases = []
    for dial in (2, 4, 5, 6):
        for status in (0, 1, 2):
            for name, settings, expected in conditions:
                settings = {"dial": dial, "operating_status": status, **settings}
                result = run(main_image, data, **settings)
                if result["native_result"] != expected or not result["aeb_predicate_observed"]:
                    raise AssertionError((name, settings, result))
                cases.append({"case": name, "settings": settings, **result})
                # Test the native GUI's actual slot8->predicate->skip behavior.
                nav = run(main_image, data, ORDINARY_MENU_NAVIGATION, navigation=True, **settings)
                if nav["resulting_ordinary_menu_slot"] != 8 + expected or not nav["aeb_predicate_observed"]:
                    raise AssertionError((name, settings, nav))
                navigation_cases.append({"case": name, "settings": settings, **nav})
    custom_cases = []
    for active in range(6):
        for custom1 in range(4):
            for custom2 in range(4):
                settings = {"picture_control": active, "custom1": custom1, "custom2": custom2}
                expected = int(active == 3 or active == 4 and custom1 == 3 or active == 5 and custom2 == 3)
                result = run(main_image, data, **settings)
                if result["native_result"] != expected:
                    raise AssertionError((settings, result))
                custom_cases.append({"settings": settings, **result})
    timer_getter_cases = []
    for dial in (2, 4, 5):
        for timer, short, auxiliary_off, expected in ((0, 0, 1, 6), (0, 0, 0, 5),
                                                       (1, 0, 1, 0), (1, 1, 1, 1)):
            settings = {"dial": dial, "timer": timer, "short_timer": short, "auxiliary_off": auxiliary_off}
            result = run(main_image, data, 0xE8008, **settings)
            if result["native_result"] != expected:
                raise AssertionError((settings, result))
            timer_getter_cases.append({"settings": settings, **result})
    report = {"scope": "complete original GUI AEB predicate, ordinary navigation and timer getter in synthetic native ARM926 fixtures",
              "source_main_sha256": MAIN_SHA256, "emulated_cpu": "ARM926",
              "predicate": hex(AEB_PREDICATE), "ordinary_navigation": hex(ORDINARY_MENU_NAVIGATION),
              "ordinary_menu_slot": 8,
              "direct_native_consumers": ["0x15f5b4", "0x15f628", "0x1d7d80"],
              "aeb_getter_in_same_state_packing_path": "0x15f654 -> 0x140448",
              "constraint_cases": cases, "ordinary_native_navigation_cases": navigation_cases,
              "custom_picture_control_cases": custom_cases, "native_timer_getter_cases": timer_getter_cases,
              "operating_status_independent": True,
              "predicate_alone_rejects_manual_mode": False,
              "explicit_program_mode_guard_still_required_for_fn": True,
              "external_call_stubs_used": False, "instruction_hooks_observe_only": True,
              "complete_sdk_apply_tail_verified_here": False, "hardware_tested": False}
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"native_predicate": hex(AEB_PREDICATE), "constraint_cases": len(cases),
                      "ordinary_navigation_cases": len(navigation_cases), "custom_cases": len(custom_cases),
                      "native_timer_getter_cases": len(timer_getter_cases), "operating_status_independent": True}, indent=2))


if __name__ == "__main__":
    main()
