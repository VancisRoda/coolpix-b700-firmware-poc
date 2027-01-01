"""Run native Fn probes on an already built and decoded local prototype.

No patch is applied by this probe. The caller supplies the privately decoded
candidate main/data images and the exact official main for regression checks.
The current prototype has an unresolved GUI status/availability gate and is
withheld from installation profiles, even if every emulated check passes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from menu_fn_aeb_lab import (availability, builder, navigate, selection_transition)
from menu_fn_routing_lab import (assignment_getter, assignment_setter_slice,
                                 getter_fixture_result, proposed_aeb_getter,
                                 retained_aeb_getter, sdk_apply_prefix, startup_frame)
from menu_runtime_ui_lab import resource_text
from ptp_emulate import MAIN_BASE, MAIN_SHA256
from runtime_sections import SECTIONS, extract_sections


def verify(stock: bytes, main: bytes, data: bytes) -> dict:
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(stock)
    original_data = sections["data"]
    if len(data) != len(original_data) + 612:
        raise ValueError("Expected the current prototype's 612-byte data append")
    if data[:len(original_data)] != original_data:
        raise ValueError("Expected the standalone Fn prototype's unchanged original data prefix")
    # Existing low-level probes do not access appended rows and take an
    # original-length RAM fixture. The full UI probes map the complete append.
    prefix = data[:SECTIONS["data"]["expanded_bytes"]]
    assignment_cases = 0
    for button in (0, 1):
        for index in range(10):
            property_id = assignment_getter(main, prefix, button, index)
            if property_id != 0x12F + index:
                raise AssertionError("Native assignment getter failed")
            written = assignment_setter_slice(main, prefix, button, index)
            if written != ((index, 0xA5) if button else (0xA5, index)):
                raise AssertionError("Native assignment setter prefix failed")
            if startup_frame(main, prefix, property_id) != (index + 1 if index < 9 else 22):
                raise AssertionError("Native Fn startup routing failed")
            assignment_cases += 1
    getter_cases = 0
    for index in range(24):
        if index != 22 and getter_fixture_result(stock, original_data, 0x12E + index) != getter_fixture_result(main, prefix, 0x12E + index):
            raise AssertionError("An original getter result or flags changed")
        getter_cases += 1
    if [proposed_aeb_getter(main, prefix, index) for index in range(4)] != [0, 1, 2, 3]:
        raise AssertionError("New Fn current-value route failed")
    retained_cases = []
    for enabled, shots, spacing in ((1, 5, 1), (1, 5, 2), (1, 5, 3),
                                     (1, 5, 255), (1, 0, 255), (0, 5, 3)):
        case = retained_aeb_getter(main, prefix, enabled, shots, spacing)
        if case["fn_picker_initial_index"] != 0:
            raise AssertionError(case)
        retained_cases.append(case)
    picker_cases = []
    for language in range(37):
        case = builder(main, data, 22, 2, language)
        active = [row for row in case["rows"] if row["kind"]]
        expected = [resource_text(stock, original_data, number, language)["text"]
                    for number in (0xC4, 0xC5, 0xC6)]
        if [row["kind"] for row in active] != [1, 2, 2, 2, 1] or [row["text"] for row in active[1:4]] != expected:
            raise AssertionError(case)
        picker_cases.append({"language_table_index": language,
                             "native_row_kinds": [row["kind"] for row in active],
                             "spacing_strings": [row["text"] for row in active[1:4]]})
    popup_cases = 0
    counts = struct.unpack_from("<25I", stock, 0xA75AE8 - MAIN_BASE)
    for frame in range(1, 22):
        for index in range(max(1, counts[frame])):
            if builder(stock, original_data, frame, index) != builder(main, data, frame, index):
                raise AssertionError("An existing popup builder result changed")
            popup_cases += 1
    select_cases = 0
    for frame in range(25):
        for index in range(10):
            before = selection_transition(stock, original_data, frame, index)
            after = selection_transition(main, data, frame, index)
            if frame == 0 and index == 9:
                if before[0] != 10 or after[0] != 22 or before[1] != after[1]:
                    raise AssertionError("New assignment select edge failed")
            elif before != after:
                raise AssertionError("An existing select edge changed")
            select_cases += 1
    availability_cases = 0
    for dial in range(9):
        for status in range(4):
            expected = [0 if dial in (2, 4, 5) and status == 2 else 1] * 4 + [0, 0, 0]
            if availability(main, data, 22, dial, status) != expected:
                raise AssertionError("Native gray-state fixture failed")
            availability_cases += 1
    navigation_cases = 0
    for unavailable in (False, True):
        for cursor in range(5):
            for direction in (8, 9):
                expected = 4 if unavailable else (cursor + (-1 if direction == 8 else 1)) % 5
                if navigate(main, data, 22, cursor, direction, [int(unavailable)] * 4 + [0, 0, 0]) != expected:
                    raise AssertionError("Native cursor bounds/gray-skip failed")
                navigation_cases += 1
    apply_cases = 0
    expected_offsets = ((0, 0, 0), (0, -3, 3), (0, -7, 7), (0, -10, 10))
    for dial in (2, 4, 5):
        for index in range(4):
            for frame in range(3):
                case = sdk_apply_prefix(main, prefix, index, frame, dial)
                if case["applied_compact_code"] != expected_offsets[index][frame]:
                    raise AssertionError(case)
                apply_cases += 1
    rejected_cases = 0
    rejected = [(6, 2, index) for index in range(5)]
    rejected += [(2, status, 3) for status in (0, 1, 3)]
    rejected += [(2, 2, index) for index in (4, 5, 6, 7, 8, 255)]
    for dial, status, index in rejected:
        case = sdk_apply_prefix(main, prefix, index, 0, dial, status)
        if case["application_allowed"] or (case["enabled"], case["shot_count"], case["spacing_index"], case["applied_compact_code"]) != (1, 3, 3, -91):
            raise AssertionError(case)
        rejected_cases += 1
    return {"scope": "native ARM926 probes on the already built, decoded standalone Fn prototype; no patch reapplied",
            "prototype_status": "withheld from installation profiles; native standalone GUI availability constraints unresolved",
            "candidate_main_sha256": hashlib.sha256(main).hexdigest(),
            "candidate_data_sha256": hashlib.sha256(data).hexdigest(),
            "candidate_data_bytes": len(data), "emulated_cpu": "ARM926",
            "external_call_stubs_used": False, "patches_reapplied": False,
            "both_fn_assignment_and_startup_cases": assignment_cases,
            "native_property_getter_cases": getter_cases,
            "retained_hidden_state_cases": retained_cases,
            "native_localized_picker_cases": picker_cases,
            "existing_native_popup_builder_cases": popup_cases,
            "complete_native_selection_edge_cases": select_cases,
            "synthetic_mode_status_availability_cases": availability_cases,
            "native_cursor_bounds_and_gray_skip_cases": navigation_cases,
            "native_sdk_wrapper_aeb_apply_prefix_cases": apply_cases,
            "native_sdk_guard_rejection_cases": rejected_cases,
            "complete_platform_ui_and_persistence_tail_verified": False,
            "standalone_gui_gate_validated": False,
            "hardware_tested": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-main", type=Path, required=True)
    parser.add_argument("--candidate-main", type=Path, required=True)
    parser.add_argument("--candidate-data", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.stock_main.read_bytes(), args.candidate_main.read_bytes(), args.candidate_data.read_bytes())
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if not isinstance(value, list)}, indent=2))


if __name__ == "__main__":
    main()
