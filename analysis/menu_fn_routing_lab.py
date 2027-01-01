"""Test a proposed tenth Fn assignment's index paths in native B700 ARM code.

This isolates the routing/getter/mode-bound setter portion of the Fn extension.
The companion menu_fn_aeb_lab.py supplies the actual rows and availability
records. This module does not update loader lengths or build a package.
Frame10 is used by white balance; the proposal uses otherwise unselected22.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import (
    UC_ARM_REG_CPSR, UC_ARM_REG_FP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R6, UC_ARM_REG_R7,
)

from menu_runtime_ui_lab import ui_arm
from ptp_emulate import MAIN_BASE, MAIN_SHA256, WORK_BASE
from runtime_sections import extract_sections


RETURN = WORK_BASE + 0x4000
CURRENT_FRAME = 0xC1D00AA8
PREVIOUS_FRAME = 0xC1C887E4
BUTTON_SELECTOR = 0xC1C166D0
FN1_SETTING = 0xC1CECC03
FN2_SETTING = 0xC1CECC04
STATE = 0xC1C005FC
CODE_ISLAND = 0x00700B9C


def branch(source: int, destination: int, condition: int = 0xE, link: bool = False) -> bytes:
    displacement = destination - source - 8
    if displacement & 3 or not -(1 << 25) <= displacement < (1 << 25):
        raise ValueError("ARM branch outside its signed range")
    word = condition << 28 | (0x0B000000 if link else 0x0A000000) | ((displacement >> 2) & 0xFFFFFF)
    return struct.pack("<I", word)


def proposed_index_image(stock: bytes) -> bytes:
    result = bytearray(stock)
    if stock[0x27D904 - MAIN_BASE:0x27D908 - MAIN_BASE] != bytes.fromhex("080050e3"):
        raise ValueError("Unexpected startup range check")
    if stock[0x27DC44 - MAIN_BASE:0x27DC48 - MAIN_BASE] != bytes.fromhex("00109b05"):
        raise ValueError("Unexpected Fn selection load")
    if stock[0xA75E49 - MAIN_BASE] != 0 or any(stock[CODE_ISLAND - MAIN_BASE:CODE_ISLAND - MAIN_BASE + 120]):
        raise ValueError("Proposed map/padding bytes differ")
    result[0x27D904 - MAIN_BASE:0x27D908 - MAIN_BASE] = bytes.fromhex("090050e3")
    result[0xA75E49 - MAIN_BASE] = 22
    result[0x27DC44 - MAIN_BASE:0x27DC48 - MAIN_BASE] = branch(0x27DC44, CODE_ISLAND, condition=0)
    # The original LDREQ is replaced by a conditional branch. The helper loads
    # the cursor, maps only9->22, preserves0..8->1..9, stores the frame and
    # recreates the original ADDS r0,type,#0 flags before its continuation.
    helper = bytes.fromhex("00109be5090051e31610a00301108112001087e5000090e2")
    helper += branch(CODE_ISLAND + 24, 0x27DD18)
    result[CODE_ISLAND - MAIN_BASE:CODE_ISLAND - MAIN_BASE + len(helper)] = helper
    # Frame22/property144 is a shared-default case, not the neighboring ISO
    # getter at1d5528. Its new route must leave all other defaults unchanged.
    getter_helper = CODE_ISLAND + 28
    getter = bytes.fromhex("160050e3")
    getter += branch(getter_helper + 4, getter_helper + 24, condition=1)
    getter += branch(getter_helper + 8, 0x140448, link=True)
    # Retained hidden five-shot state can yield5..7. It must not initialize a
    # five-row picker outside0..3 or onto its Fn-return row. Do not change state.
    getter += bytes.fromhex("030050e30000a083")  # cmp r0,#3; movhi r0,#0
    getter += bytes.fromhex("0080bde8")  # pop{pc}: original getter saved its LR.
    getter += bytes.fromhex("170050e3")  # restore the original cmp index,#23 flags.
    getter += branch(getter_helper + 28, 0xC28FC)
    result[getter_helper - MAIN_BASE:getter_helper - MAIN_BASE + len(getter)] = getter
    result[0x1D5530 - MAIN_BASE:0x1D5534 - MAIN_BASE] = branch(0x1D5530, getter_helper)
    # Keep the generic Fn dialog callbacks. The previously empty frame22
    # setting slot now references the existing ordinary AEB SDK setter.
    if stock[0x74DC30 - MAIN_BASE:0x74DC34 - MAIN_BASE] != bytes(4):
        raise ValueError("Expected the original unused frame22 setter slot")
    guard_helper = CODE_ISLAND + 60
    guard = bytes.fromhex("10402de9")  # push{r4,lr}
    guard += branch(guard_helper + 4, 0x244324, link=True)  # native cursor getter
    guard += bytes.fromhex("030050e3")
    guard += branch(guard_helper + 12, guard_helper + 48, condition=8)  # reject above3
    guard += branch(guard_helper + 16, 0x163B74, link=True)  # ordinary photo-status gate
    guard += bytes.fromhex("020050e3")
    guard += branch(guard_helper + 24, guard_helper + 48, condition=1)
    guard += bytes.fromhex("0200a0e3")
    guard += branch(guard_helper + 32, 0x1CBE94, link=True)  # native program-mode getter
    guard += bytes.fromhex("020050e30a0050130b005013")  # allowP2/S10/A11, rejectM12
    guard += bytes.fromhex("1040bde8")
    guard += branch(guard_helper + 52, 0xEE274, condition=0)
    guard += bytes.fromhex("1eff2fe1")
    result[guard_helper - MAIN_BASE:guard_helper - MAIN_BASE + len(guard)] = guard
    struct.pack_into("<I", result, 0x74DC30 - MAIN_BASE, guard_helper)
    return bytes(result)


def assignment_getter(main: bytes, data: bytes, button: int, stored: int) -> int:
    uc = ui_arm(main, data)
    uc.mem_write(BUTTON_SELECTOR, struct.pack("<I", button))
    uc.mem_write(FN1_SETTING, bytes([stored]))
    uc.mem_write(FN2_SETTING, bytes([stored]))
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x1D5430, RETURN, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Fn assignment getter did not return")
    return uc.reg_read(UC_ARM_REG_R0)


def assignment_setter_slice(main: bytes, data: bytes, button: int, index: int) -> tuple[int, int]:
    uc = ui_arm(main, data)
    uc.mem_write(BUTTON_SELECTOR, struct.pack("<I", button))
    uc.mem_write(FN1_SETTING, b"\xa5\xa5")
    uc.mem_write(STATE + 0x99, bytes([index]))
    uc.emu_start(0xEFC98, 0xEFCB8, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != 0xEFCB8:
        raise RuntimeError("Fn setter slice did not reach persistence handoff")
    return tuple(uc.mem_read(FN1_SETTING, 2))


def startup_frame(main: bytes, data: bytes, property_id: int) -> int:
    uc = ui_arm(main, data)
    uc.reg_write(UC_ARM_REG_R6, property_id)
    uc.emu_start(0x27D8FC, 0x27D924, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != 0x27D924:
        raise RuntimeError("Fn startup slice did not reach its constructor")
    current = struct.unpack("<I", bytes(uc.mem_read(CURRENT_FRAME, 4)))[0]
    previous = struct.unpack("<I", bytes(uc.mem_read(PREVIOUS_FRAME, 4)))[0]
    if current != previous:
        raise AssertionError("Fn startup frame fields disagree")
    return current


def choose_frame(main: bytes, data: bytes, frame: int, index: int) -> tuple[int, int]:
    uc = ui_arm(main, data)
    result_pointer = WORK_BASE + 0x3000
    cursor_pointer = WORK_BASE + 0x3100
    uc.mem_write(result_pointer, struct.pack("<I", 0xA5A5A5A5))
    uc.mem_write(cursor_pointer, struct.pack("<I", index))
    uc.reg_write(UC_ARM_REG_R1, frame)
    uc.reg_write(UC_ARM_REG_R7, result_pointer)
    uc.reg_write(UC_ARM_REG_FP, cursor_pointer)
    end = 0x27DD18 if frame == 0 else 0x27DC54
    uc.emu_start(0x27DC38, end, count=100)
    if uc.reg_read(UC_ARM_REG_PC) != end:
        raise RuntimeError("Fn selection slice reached an unexpected path")
    return struct.unpack("<I", bytes(uc.mem_read(result_pointer, 4)))[0], uc.reg_read(UC_ARM_REG_CPSR) & 0xF0000000


def proposed_aeb_getter(main: bytes, data: bytes, index: int) -> int:
    uc = ui_arm(main, data)
    uc.mem_write(0xC1C10058, bytes([index != 0]))
    uc.mem_write(STATE + 0xBC, bytes([3, index]))
    uc.reg_write(UC_ARM_REG_R0, 0x144)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x1D545C, RETURN, count=500)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Proposed frame22 getter did not return")
    return uc.reg_read(UC_ARM_REG_R0)


def retained_aeb_getter(main: bytes, data: bytes, enabled: int, shots: int,
                        spacing: int) -> dict:
    uc = ui_arm(main, data)
    uc.mem_write(0xC1C10058, bytes([enabled]))
    uc.mem_write(STATE + 0xBC, bytes([shots, spacing]))
    original = (enabled, shots, spacing)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x140448, RETURN, count=100)
    native_index = uc.reg_read(UC_ARM_REG_R0)
    uc.reg_write(UC_ARM_REG_R0, 0x144)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x1D545C, RETURN, count=1000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Retained AEB getter fixture did not return")
    after = (uc.mem_read(0xC1C10058, 1)[0], *tuple(uc.mem_read(STATE + 0xBC, 2)))
    if original != after:
        raise AssertionError("Fn getter mutated retained AEB state")
    return {"enabled": enabled, "shot_count": shots, "spacing_index": spacing,
            "native_aeb_getter_value": native_index,
            "fn_picker_initial_index": uc.reg_read(UC_ARM_REG_R0),
            "underlying_aeb_state_unchanged": True}


def getter_fixture_result(main: bytes, data: bytes, property_id: int) -> tuple[int, int]:
    uc = ui_arm(main, data)
    uc.mem_write(0xC1C10058, b"\x01")
    uc.mem_write(STATE + 0xBC, b"\x03\x02")
    uc.reg_write(UC_ARM_REG_R0, property_id)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x1D545C, RETURN, count=3000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Fn property getter did not return in the initialized-RAM fixture")
    return uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_CPSR) & 0xF0000000


def sdk_apply_prefix(main: bytes, data: bytes, index: int, frame: int,
                     dial: int = 2, photo_status: int = 2) -> dict:
    """Resolve the actual SDK setter and run through its complete AEB call.

    The remaining platform/UI/persistence work after this setter call is not
    modeled, and its mode availability is a separate unresolved requirement.
    """
    uc = ui_arm(main, data)
    uc.reg_write(UC_ARM_REG_R0, 0x144)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0xE4A1C, RETURN, count=4000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("SDK descriptor lookup did not return")
    descriptor = uc.reg_read(UC_ARM_REG_R0)
    setter = struct.unpack("<I", bytes(uc.mem_read(descriptor + 8, 4)))[0]
    if descriptor != 0x74DC28 or setter != CODE_ISLAND + 60:
        raise AssertionError((descriptor, setter))
    uc.mem_write(STATE + 0x99, bytes([index]))
    uc.mem_write(STATE + 0xA8, b"\x01")
    uc.mem_write(0xC1CFBCD9, b"\0")
    uc.mem_write(0xC1C10045, bytes([dial]))
    uc.mem_write(0xC1C0D330, bytes([photo_status]))
    uc.mem_write(STATE + 0x9B, b"\0")
    uc.mem_write(STATE + 0xBC, b"\x03\x03")
    uc.mem_write(0xC1C10058, b"\x01")
    uc.mem_write(0xC1C10057, bytes([frame]))
    uc.mem_write(0xC1CECC5C, b"\xa5")
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    allowed = dial in (2, 4, 5) and photo_status == 2 and index <= 3
    handoff = (0xEE290 if index == 0 else 0xEE2C8) if allowed else RETURN
    uc.emu_start(setter, handoff, count=4000)
    if uc.reg_read(UC_ARM_REG_PC) != handoff:
        raise RuntimeError("SDK AEB wrapper did not reach its post-apply handoff")
    code = uc.mem_read(0xC1CECC5C, 1)[0]
    return {"menu_index": index, "frame": frame, "dial_fixture_index": dial,
            "photo_status_fixture": photo_status, "application_allowed": allowed,
            "sdk_descriptor": hex(descriptor),
            "resolved_setter": hex(setter), "enabled": uc.mem_read(0xC1C10058, 1)[0],
            "shot_count": uc.mem_read(STATE + 0xBC, 1)[0],
            "spacing_index": uc.mem_read(STATE + 0xBD, 1)[0],
            "applied_compact_code": code - 256 if code & 0x80 else code}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    stock = args.main.read_bytes()
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        parser.error("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(stock)
    data = sections["data"]
    candidate = proposed_index_image(stock)
    assignment_cases = []
    for button in (0, 1):
        for index in range(10):
            property_id = assignment_getter(stock, data, button, index)
            if property_id != 0x12F + index:
                raise AssertionError("Stored Fn index did not round-trip through its native getter")
            written = assignment_setter_slice(stock, data, button, index)
            expected = (index, 0xA5) if button else (0xA5, index)
            if written != expected:
                raise AssertionError((button, index, written, expected))
            actual = startup_frame(candidate, data, property_id)
            if actual != (index + 1 if index < 9 else 22):
                raise AssertionError("Proposed startup index routing differs")
            assignment_cases.append({"button_selector": button, "stored_index": index,
                                     "property_id": hex(property_id), "candidate_frame": actual})
    for frame in range(25):
        for index in range(10):
            original = choose_frame(stock, data, frame, index)
            proposed = choose_frame(candidate, data, frame, index)
            if frame == 0 and index == 9:
                if original[0] != 10 or proposed[0] != 22 or original[1] != proposed[1]:
                    raise AssertionError("New assignment failed to select frame22 with original flags")
            elif original != proposed:
                raise AssertionError((frame, index, original, proposed))
    if [proposed_aeb_getter(candidate, data, i) for i in range(4)] != [0, 1, 2, 3]:
        raise AssertionError("Frame22 AEB getter binding failed")
    retained_cases = []
    for enabled, shots, spacing in ((1, 5, 1), (1, 5, 2), (1, 5, 3),
                                     (1, 5, 255), (1, 0, 255), (0, 5, 3)):
        case = retained_aeb_getter(candidate, data, enabled, shots, spacing)
        if case["fn_picker_initial_index"] != 0:
            raise AssertionError(case)
        retained_cases.append(case)
    getter_cases = []
    for index in range(24):
        before = getter_fixture_result(stock, data, 0x12E + index)
        after = getter_fixture_result(candidate, data, 0x12E + index)
        if index != 22 and before != after:
            raise AssertionError((index, before, after))
        getter_cases.append({"frame_index": index, "property_id": hex(0x12E + index),
                             "stock_value": before[0], "candidate_value": after[0],
                             "stock_nzcv": hex(before[1]), "candidate_nzcv": hex(after[1])})
    apply_cases = []
    expected_codes = ((0, 0, 0), (0, -3, 3), (0, -7, 7), (0, -10, 10))
    for dial in (2, 4, 5):  # native complete mode getter: P,S,A respectively
        for index in range(4):
            for frame in range(3):
                applied = sdk_apply_prefix(candidate, data, index, frame, dial)
                if applied["applied_compact_code"] != expected_codes[index][frame]:
                    raise AssertionError(applied)
                if (applied["enabled"], applied["shot_count"], applied["spacing_index"]) != (
                        int(index != 0), 3 if index else 0, index):
                    raise AssertionError(applied)
                apply_cases.append(applied)
    rejected_cases = []
    for dial, photo_status, index in ((6, 2, i) for i in range(5)):
        rejected_cases.append(sdk_apply_prefix(candidate, data, index, 0, dial, photo_status))
    for photo_status in (0, 1, 3):
        rejected_cases.append(sdk_apply_prefix(candidate, data, 3, 0, 2, photo_status))
    for index in (4, 5, 6, 7, 8, 255):
        rejected_cases.append(sdk_apply_prefix(candidate, data, index, 0, 2, 2))
    for rejected in rejected_cases:
        if rejected["application_allowed"] or (rejected["enabled"], rejected["shot_count"],
                rejected["spacing_index"], rejected["applied_compact_code"]) != (1, 3, 3, -91):
            raise AssertionError(rejected)
    report = {"scope": "in-memory Fn index-routing experiment; incomplete and not buildable as a full UI feature",
              "emulated_cpu": "ARM926",
              "assignment_setter_getter_cases": assignment_cases,
              "selection_cases": 250, "existing_paths_and_flags_preserved": True,
              "native_getter_initialized_ram_fixture_cases": getter_cases,
              "existing_23_property_results_and_flags_preserved": True,
              "proposed_tenth_assignment_frame": 22, "frame22_getter_reads_aeb_indices": [0, 1, 2, 3],
              "hidden_or_invalid_retained_aeb_getter_cases": retained_cases,
              "sdk_native_lookup_wrapper_and_apply_prefix_cases": apply_cases,
              "sdk_mode_status_and_out_of_range_rejection_cases": rejected_cases,
              "external_call_stubs_used": False,
              "text_padding_address": hex(CODE_ISLAND), "proposed_helper_bytes": 120,
              "loader_text_length_update_applied": False,
              "expanded_data_append_and_new_rows_implemented": False,
              "sdk_setter_slot_bound_and_native_prefix_verified": True,
              "complete_fn_setting_application_verified": False,
              "m_mode_rejected_in_native_mode_getter_fixture": True, "hardware_tested": False}
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
