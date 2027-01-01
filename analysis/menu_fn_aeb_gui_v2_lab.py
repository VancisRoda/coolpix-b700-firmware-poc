"""Second Fn AEB prototype: ordinary GUI constraints, without the PTP gate.

The first 312-byte prototype is retained separately for reproducibility. This
variant replaces only its two original helper bodies. A P/S/A mode check and
the actual native GUI AEB predicate0x160898 govern both application and gray
availability. It retains the same bounded tables, picker text and layout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

from aeb_gui_availability_lab import CALLEE_SAVED
from aeb_gui_constraints_lab import invoke, snapshot
from menu_fn_aeb_lab import (CODE_ISLAND, DATA_BASE, builder, candidate_sources,
                             navigate, selection_transition, source_journal, words)
from menu_fn_gui_aeb_constraints_lab import AEB_PREDICATE, STATE, fixture
from menu_fn_routing_lab import branch, retained_aeb_getter
from ptp_emulate import MAIN_BASE, MAIN_SHA256, WORK_BASE
from runtime_sections import SECTIONS, extract_sections


GUARD = CODE_ISLAND + 60
AVAILABILITY_HELPER = CODE_ISLAND + 264
RETURN = WORK_BASE + 0x4000


def setter_guard(address: int = GUARD) -> bytes:
    result = words(0xE92D4010)  # push {r4,lr}
    result += branch(address + 4, 0x244324, link=True)
    result += words(0xE3500003)
    result += branch(address + 12, address + 48, condition=8)
    result += words(0xE3A00002)
    result += branch(address + 20, 0x1CBE94, link=True)
    result += words(0xE3500002, 0x1350000A, 0x1350000B)
    result += branch(address + 36, address + 48, condition=1)
    result += branch(address + 40, AEB_PREDICATE, link=True)
    result += words(0xE3500000, 0xE8BD4010)
    result += branch(address + 52, 0xEE274, condition=0)
    result += words(0xE12FFF1E)
    if len(result) != 60:
        raise AssertionError("Unexpected v2 setter size")
    return result


def availability_helper(address: int = AVAILABILITY_HELPER) -> bytes:
    result = words(0xE92D4010, 0xE3A00002)
    result += branch(address + 8, 0x1CBE94, link=True)
    result += words(0xE3500002, 0x1350000A, 0x1350000B,
                    0x13A00001, 0x18BD8010)
    result += branch(address + 32, AEB_PREDICATE, link=True)
    result += words(0xE8BD8010, 0xE1A00000, 0xE1A00000)
    if len(result) != 48:
        raise AssertionError("Unexpected v2 availability size")
    return result


def candidate_v2(stock: bytes, data: bytes) -> tuple[bytes, bytes, dict]:
    baseline_main, appended_data, plan = candidate_sources(stock, data)
    result = bytearray(baseline_main)
    result[GUARD - MAIN_BASE:GUARD - MAIN_BASE + 60] = setter_guard()
    result[AVAILABILITY_HELPER - MAIN_BASE:AVAILABILITY_HELPER - MAIN_BASE + 48] = availability_helper()
    plan = dict(plan)
    plan["text_content_hex"] = bytes(result[CODE_ISLAND - MAIN_BASE:CODE_ISLAND - MAIN_BASE + 312]).hex()
    plan["variant"] = "GUI v2: native program and ordinary AEB availability"
    plan["ptp_operating_status_gate_used"] = False
    plan["native_aeb_gui_predicate"] = hex(AEB_PREDICATE)
    return bytes(result), appended_data, plan


def journal_v2(stock: bytes, data: bytes) -> dict:
    _, _, plan = candidate_v2(stock, data)
    journal = source_journal(stock, data)
    journal["purpose"] = "UNFLASHED tenth Fn AEB assignment v2: native P/S/A plus ordinary GUI constraints; no PTP-only status gate"
    journal["supersedes_restricted_prototype"] = "fn_aeb_shortcut_lab_v16.json"
    journal["native_gui_predicate"] = hex(AEB_PREDICATE)
    journal["extensions"][0]["content_hex"] = plan["text_content_hex"]
    return journal


def machine(main: bytes, data: bytes, **settings):
    uc = fixture(main, data[:SECTIONS["data"]["expanded_bytes"]], **settings)
    uc.mem_write(DATA_BASE, data)
    return uc


def availability_v2(main: bytes, data: bytes, **settings) -> list[int]:
    uc = machine(main, data, **settings)
    uc.reg_write(UC_ARM_REG_R0, 22)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x27CE40, RETURN, count=20000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("V2 native availability constructor did not return")
    return list(struct.unpack("<7I", bytes(uc.mem_read(0xC1C884E0, 28))))


def apply_v2(main: bytes, data: bytes, index: int, frame: int, *, allowed: bool,
             entry: int = GUARD, **settings) -> dict:
    uc = machine(main, data, **settings)
    saved = {reg: 0xA0A00000 + index for index, reg in enumerate(CALLEE_SAVED)}
    for reg, value in saved.items():
        uc.reg_write(reg, value)
    descriptor = invoke(uc, 0xE4A1C, saved, 0x144)
    setter = struct.unpack("<I", bytes(uc.mem_read(descriptor + 8, 4)))[0]
    if descriptor != 0x74DC28 or setter != GUARD:
        raise AssertionError("SDK did not resolve the v2 guarded setter")
    uc.mem_write(STATE + 0x99, bytes([index]))
    uc.mem_write(STATE + 0x9B, b"\0")
    uc.mem_write(STATE + 0xBC, b"\x03\x03")
    uc.mem_write(0xC1C10058, b"\1")
    uc.mem_write(0xC1C10059, b"\1")
    uc.mem_write(0xC1C10057, bytes([frame]))
    uc.mem_write(0xC1CECC5C, b"\xa5")
    uc.mem_write(STATE + 0xA3, b"\2")
    uc.mem_write(0xC1CECC39, b"\2")
    uc.mem_write(0xC1CFBC5C, words(0x1357247F))
    invoke(uc, entry, saved)
    value = uc.mem_read(0xC1CECC5C, 1)[0]
    native_state = snapshot(uc, saved)
    return {"menu_index": index, "frame": frame, "settings": settings,
            "expected_application_allowed": allowed,
            "invoked_entry": hex(entry), "complete_native_return": True,
            "stack_and_callee_saved_registers_preserved": True,
            "enabled": uc.mem_read(0xC1C10058, 1)[0],
            "shot_count": uc.mem_read(STATE + 0xBC, 1)[0],
            "spacing_index": uc.mem_read(STATE + 0xBD, 1)[0],
            "applied_compact_code": value - 256 if value & 0x80 else value,
            "native_state_snapshot": native_state}


def verify_v2(stock: bytes, main: bytes, data: bytes, baseline_main: bytes | None = None) -> dict:
    baseline_main = baseline_main or stock
    conditions = [("ordinary", {}, True), ("self_timer", {"timer": 1}, False),
                  ("self_timer_nonzero", {"timer": 255}, False),
                  ("smile_timer", {"auxiliary_off": 0}, False),
                  ("multiple_exposure", {"multiple_exposure": 1}, False),
                  ("monochrome", {"picture_control": 3}, False),
                  ("custom1_monochrome", {"picture_control": 4, "custom1": 3}, False),
                  ("custom2_monochrome", {"picture_control": 5, "custom2": 3}, False),
                  ("scene_flag_one", {"scene_flag": 1}, False)]
    availability_cases, application_cases = [], []
    for dial in (2, 4, 5, 6):
        for status in (0, 1, 2):
            for name, changes, available in conditions:
                allowed = available and dial in (2, 4, 5)
                settings = {"dial": dial, "operating_status": status, **changes}
                gray = availability_v2(main, data, **settings)
                if gray != [int(not allowed)] * 4 + [0, 0, 0]:
                    raise AssertionError((name, settings, gray))
                availability_cases.append({"case": name, "settings": settings, "native_gray_states": gray})
                for index in range(4):
                    # All three frames for ordinary allowed use; one frame is
                    # sufficient to prove a rejected selection changes no AEB state.
                    for frame in range(3) if allowed else (0,):
                        case = apply_v2(main, data, index, frame, allowed=allowed, **settings)
                        if allowed:
                            ordinary = apply_v2(main, data, index, frame, allowed=True, entry=0xEE274, **settings)
                            if case["native_state_snapshot"] != ordinary["native_state_snapshot"]:
                                raise AssertionError(("Fn state differs from ordinary complete SDK setter", case, ordinary))
                            expected = (int(index != 0), 3 if index else 0, index, ordinary["applied_compact_code"])
                            case["matches_complete_ordinary_sdk_state"] = True
                        else:
                            expected = (1, 3, 3, -91)
                        actual = (case["enabled"], case["shot_count"], case["spacing_index"], case["applied_compact_code"])
                        if actual != expected:
                            raise AssertionError((case, expected))
                        application_cases.append({"case": name, **case})
    bounds_cases = []
    for index in (4, 5, 6, 7, 8, 255):
        case = apply_v2(main, data, index, 0, allowed=False)
        if (case["enabled"], case["shot_count"], case["spacing_index"], case["applied_compact_code"]) != (1, 3, 3, -91):
            raise AssertionError(case)
        bounds_cases.append(case)
    locale_cases = []
    for language in range(37):
        before = builder(baseline_main, data, 4, 0, language)
        after = builder(main, data, 4, 0, language)
        if before != after:
            raise AssertionError("An existing WB popup changed")
        case = builder(main, data, 22, 2, language)
        if [row["kind"] for row in case["rows"] if row["kind"]] != [1, 2, 2, 2, 1]:
            raise AssertionError(case)
        locale_cases.append({"language_table_index": language,
                             "spacing_strings": [row["text"] for row in case["rows"] if row["kind"] == 2]})
    return {"scope": "native ARM926 GUI-v2 Fn AEB prototype through complete guarded and ordinary SDK returns; physical operation remains untested",
            "candidate_main_sha256": hashlib.sha256(main).hexdigest(),
            "candidate_data_sha256": hashlib.sha256(data).hexdigest(),
            "emulated_cpu": "ARM926", "external_call_stubs_used": False,
            "ptp_operating_status_gate_used": False,
            "native_gui_aeb_predicate": hex(AEB_PREDICATE),
            "native_availability_cases": availability_cases,
            "native_sdk_application_cases": application_cases,
            "out_of_range_setter_cases": bounds_cases,
            "native_locale_picker_and_old_wb_regression_cases": locale_cases,
            "complete_native_sdk_setter_return_verified": True,
            "nonvolatile_persistence_or_capture_verified": False,
            "hardware_tested": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    stock = args.main.read_bytes()
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        parser.error("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(stock)
    main_image, data, plan = candidate_v2(stock, sections["data"])
    report = verify_v2(stock, main_image, data)
    report["append_plan"] = plan
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.journal:
        journal = journal_v2(stock, sections["data"])
        if args.journal.exists():
            existing = json.loads(args.journal.read_text(encoding="utf-8"))
            if "expected_output_sha256" in existing:
                for key in ("domain", "input_main_sha256", "input_runtime_data_sha256", "components", "extensions"):
                    if existing[key] != journal[key]:
                        raise ValueError("Refusing to overwrite a pinned journal with changed inputs or components; use a new filename")
                journal["expected_output_sha256"] = existing["expected_output_sha256"]
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"variant": "GUI v2", "native_availability_cases": len(report["native_availability_cases"]),
                      "native_application_cases": len(report["native_sdk_application_cases"]),
                      "text_bytes": plan["text_bytes"], "data_bytes": plan["data_bytes"],
                      "ptp_operating_status_gate_used": False}, indent=2))


if __name__ == "__main__":
    main()
