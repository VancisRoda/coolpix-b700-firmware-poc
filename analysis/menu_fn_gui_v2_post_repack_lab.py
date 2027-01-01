"""Verify an already built GUI-v2 Fn image, including composed Toolbox data.

The candidate is never patched by this probe. A separate regression baseline
undoes only the Fn journal's main components while retaining every composed
resource and unrelated code edit. This lets old Fn/WB paths be compared using
the same current language resources, including AEB2.0 and other label changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from menu_fn_aeb_gui_v2_lab import verify_v2
from menu_fn_aeb_lab import (CODE_ISLAND, DATA_BASE, builder, navigate, selection_transition)
from menu_fn_routing_lab import (assignment_getter, assignment_setter_slice,
                                 getter_fixture_result, retained_aeb_getter, startup_frame)
from menu_runtime_ui_lab import resource_text
from ptp_emulate import MAIN_BASE, MAIN_SHA256
from runtime_sections import SECTIONS, extract_sections


def audit(stock: bytes, main: bytes, data: bytes, journal: dict) -> tuple[bytes, dict]:
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(stock)
    stock_data = sections["data"]
    if len(data) != len(stock_data) + 612:
        raise ValueError("Expected the GUI-v2 612-byte append")
    if journal.get("input_main_sha256") != MAIN_SHA256 or journal.get("input_runtime_data_sha256") != hashlib.sha256(stock_data).hexdigest():
        raise ValueError("Journal input scope differs")
    baseline = bytearray(main)
    component_count = 0
    for component in journal["components"]:
        if component["domain"] != "main":
            raise ValueError("Unexpected Fn journal component domain")
        for patch in component["patches"]:
            offset = int(patch["offset"], 0)
            original, replacement = bytes.fromhex(patch["expected"]), bytes.fromhex(patch["replacement"])
            if len(original) != len(replacement) or main[offset:offset + len(replacement)] != replacement:
                raise ValueError("Actual candidate does not contain a declared Fn main component")
            if stock[offset:offset + len(original)] != original:
                raise ValueError("Fn component original bytes do not match exact stock")
            baseline[offset:offset + len(original)] = original
            component_count += 1
    sizes = {}
    for extension in journal["extensions"]:
        if int(extension["relative_offset"], 0) != 0:
            raise ValueError("Unexpected Fn extension offset")
        if "content_hex" in extension:
            expected = bytes.fromhex(extension["content_hex"])
        else:
            parts = []
            for fragment in extension["fragments"]:
                if "hex" in fragment:
                    parts.append(bytes.fromhex(fragment["hex"]))
                else:
                    if fragment["source_domain"] != "runtime.data":
                        raise ValueError("Unexpected Fn fragment source")
                    offset, length = int(fragment["offset"], 0), fragment["length"]
                    if not 0 <= offset <= len(stock_data) - length:
                        raise ValueError("Fn source fragment is outside stock data")
                    parts.append(stock_data[offset:offset + length])
            expected = b"".join(parts)
        if extension["section"] == "text":
            actual = main[CODE_ISLAND - MAIN_BASE:CODE_ISLAND - MAIN_BASE + len(expected)]
        elif extension["section"] == "data":
            actual = data[len(stock_data):]
        else:
            raise ValueError("Unexpected Fn extension section")
        if actual != expected:
            raise ValueError("Already decoded append differs from its source journal")
        sizes[extension["section"]] = len(expected)
    if sizes != {"text": 312, "data": 612}:
        raise ValueError("Unexpected GUI-v2 allocation sizes")
    if struct.unpack_from("<I", main, 0x1100)[0] != 0x63F39C + 312 or struct.unpack_from("<I", main, 0x11FC)[0] != 0x63F39C + 312:
        raise ValueError("Actual text loader lengths do not include the helper")
    ram_descriptor = struct.unpack_from("<I", main, SECTIONS["data"]["descriptor_offset"] + 20)[0] - MAIN_BASE
    if struct.unpack_from("<I", main, ram_descriptor + 12)[0] != len(data):
        raise ValueError("Actual linked data length differs from supplied expanded data")
    return bytes(baseline), {"candidate_main_components_verified": component_count,
                             "actual_text_append_bytes": sizes["text"], "actual_data_append_bytes": sizes["data"],
                             "text_and_data_loader_lengths_verified": True,
                             "source_copy_fragments_match_supplied_stock": True,
                             "candidate_runtime_prefix_modified_from_stock": data[:len(stock_data)] != stock_data,
                             "candidate_patches_reapplied": False,
                             "regression_baseline_only_undoes_fn_main_components": True,
                             "same_composed_resources_used_for_old_path_comparison": True}


def verify(stock: bytes, main: bytes, data: bytes, journal: dict) -> dict:
    baseline, layout = audit(stock, main, data, journal)
    prefix = data[:SECTIONS["data"]["expanded_bytes"]]
    assignments = 0
    for button in (0, 1):
        for index in range(10):
            property_id = assignment_getter(main, prefix, button, index)
            if property_id != 0x12F + index or assignment_setter_slice(main, prefix, button, index) != ((index, 0xA5) if button else (0xA5, index)):
                raise AssertionError("A native Fn assignment path failed")
            if startup_frame(main, prefix, property_id) != (index + 1 if index < 9 else 22):
                raise AssertionError("A native Fn startup path failed")
            assignments += 1
    getters = 0
    for index in range(24):
        if index != 22 and getter_fixture_result(baseline, prefix, 0x12E + index) != getter_fixture_result(main, prefix, 0x12E + index):
            raise AssertionError("An old getter result or flags changed")
        getters += 1
    hidden = []
    for enabled, shots, spacing in ((1, 5, 1), (1, 5, 2), (1, 5, 3),
                                     (1, 5, 255), (1, 0, 255), (0, 5, 3)):
        case = retained_aeb_getter(main, prefix, enabled, shots, spacing)
        if case["fn_picker_initial_index"] != 0:
            raise AssertionError(case)
        hidden.append(case)
    popups = 0
    counts = struct.unpack_from("<25I", baseline, 0xA75AE8 - MAIN_BASE)
    for frame in range(1, 22):
        for index in range(max(1, counts[frame])):
            if builder(baseline, data, frame, index) != builder(main, data, frame, index):
                raise AssertionError("An existing native popup changed")
            popups += 1
    transitions = 0
    for frame in range(25):
        for index in range(10):
            before, after = selection_transition(baseline, data, frame, index), selection_transition(main, data, frame, index)
            if frame == 0 and index == 9:
                if before[0] != 10 or after[0] != 22 or before[1] != after[1]:
                    raise AssertionError("New Fn select edge failed")
            elif before != after:
                raise AssertionError("An existing complete select edge changed")
            transitions += 1
    locales = []
    for language in range(37):
        case = builder(main, data, 22, 2, language)
        actual = [row["text"] for row in case["rows"] if row["kind"] == 2]
        expected = [resource_text(main, prefix, number, language)["text"] for number in (0xC4, 0xC5, 0xC6)]
        if actual != expected or any(len(text) != 4 for text in actual):
            raise AssertionError("Localized Fn rows differ from actual composed resources")
        locales.append({"language_table_index": language, "spacing_strings": actual})
    navigation = 0
    for unavailable in (False, True):
        for cursor in range(5):
            for direction in (8, 9):
                expected = 4 if unavailable else (cursor + (-1 if direction == 8 else 1)) % 5
                if navigate(main, data, 22, cursor, direction, [int(unavailable)] * 4 + [0, 0, 0]) != expected:
                    raise AssertionError("Native cursor bounds or unavailable-row skip failed")
                navigation += 1
    first_page = builder(main, data, 0, 9)
    if [row["content_word"] for row in first_page["rows"] if row["kind"]] != [0x1AB, 0x2DD, 0x1AC]:
        raise AssertionError("The tenth Fn assignment is missing from its native page")
    sdk = verify_v2(stock, main, data, baseline)
    return {"scope": "actual built/decompressed GUI-v2 candidate; all composed resource-prefix edits retained; no candidate patch reapplied",
            "candidate_main_sha256": hashlib.sha256(main).hexdigest(),
            "candidate_data_sha256": hashlib.sha256(data).hexdigest(),
            "emulated_cpu": "ARM926", "layout_and_journal_audit": layout,
            "native_fn_assignment_and_startup_cases": assignments,
            "native_property_getter_cases": getters, "retained_hidden_state_cases": hidden,
            "existing_native_popup_builder_cases": popups,
            "complete_native_selection_edge_cases": transitions,
            "actual_localized_spacing_cases": locales,
            "native_cursor_bounds_and_gray_skip_cases": navigation,
            "complete_sdk_and_gui_constraints": sdk,
            "external_call_stubs_used": False, "hardware_tested": False,
            "nonvolatile_persistence_and_capture_verified": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-main", type=Path, required=True)
    parser.add_argument("--candidate-main", type=Path, required=True)
    parser.add_argument("--candidate-data", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    journal = json.loads(args.journal.read_text(encoding="utf-8"))
    report = verify(args.stock_main.read_bytes(), args.candidate_main.read_bytes(), args.candidate_data.read_bytes(), journal)
    report["journal_sha256"] = hashlib.sha256(args.journal.read_bytes()).hexdigest()
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"candidate_main_sha256": report["candidate_main_sha256"],
                      "candidate_data_sha256": report["candidate_data_sha256"],
                      "old_popup_cases": report["existing_native_popup_builder_cases"],
                      "old_selection_cases": report["complete_native_selection_edge_cases"],
                      "gui_constraint_cases": len(report["complete_sdk_and_gui_constraints"]["native_availability_cases"]),
                      "complete_sdk_calls": len(report["complete_sdk_and_gui_constraints"]["native_sdk_application_cases"]),
                      "candidate_patches_reapplied": False}, indent=2))


if __name__ == "__main__":
    main()
