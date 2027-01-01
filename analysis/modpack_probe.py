"""Run feature checks against an actual pinned COMBINED local image.

This reads a built file, checks its profile hash, and executes its instructions.
It does not rebuild isolated replacements in place of testing the combination.
No camera, SD card or nonvolatile write is involved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from b700poc.container import decode, records
from b700poc.modpack import load_catalog, resolve_features
from exposure_full_call_lab import get_full, set_full
from exposure_symmetric23_lab import CODES, STOCK_CODES, VALUES
from exposure_aeb_spacing_lab import AebMachine
from exposure_core23_lab import index_route
from exposure_alt_commit_lab import commit as alternate_commit
from exposure_halfstep30_lab import CODES as HALF_CODES, VALUES as HALF_VALUES
from menu_mods_lab import auto_off_get, auto_off_set, string_at, timer_units
from video_bitrate_lab import Harness
from video_record_limit_lab import cap_and_consumer
from video_mode_scan import MAIN_BASE, MAIN_SHA256
from unicorn.arm_const import UC_CPU_ARM_926


def probe(stock: bytes, candidate: bytes, features: list[str]) -> dict:
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official B700 V1.6 main.payload")
    checks = {}
    exposure = []
    halfsteps = "exposure-halfstep30" in features
    symmetric = bool({"exposure-symmetric23", "exposure-core23", "exposure-core23-v2"} & set(features)) or halfsteps
    values, codes = (HALF_VALUES, HALF_CODES) if halfsteps else (VALUES, CODES)
    cpu_model = UC_CPU_ARM_926 if {"exposure-core23-v2", "exposure-halfstep30"} & set(features) else None
    if "exposure-v2" in features:
        raise ValueError("This combined verifier targets coherent symmetric endpoints, not superseded V2")
    for value, code, stock_code in zip(values, codes, STOCK_CODES):
        requested = value if symmetric else 2000 if value == 2333 else -2000 if value == -2333 else value
        expected_code = code if symmetric else stock_code
        expected_value = requested
        if "usb-remap" in features and requested == 1666:
            expected_code, expected_value = 20, 2000
        written = set_full(candidate, requested, cpu_model=cpu_model)
        read = get_full(candidate, expected_code, cpu_model=cpu_model)
        if written["status"] != 0 or written["state_code"] != expected_code or read["value"] != expected_value:
            raise AssertionError((requested, written, read))
        exposure.append({"requested": requested, "compact_code": expected_code, "readback": read["value"]})
    checks["complete_exposure_calls"] = exposure
    if {"exposure-core23", "exposure-core23-v2", "exposure-halfstep30"} & set(features):
        for code in range(-128, 128):
            if index_route(candidate, code, flash=True, cpu_model=cpu_model) != index_route(stock, code, flash=True, cpu_model=cpu_model):
                raise AssertionError(("flash inverse route changed", code))
        checks["all_256_flash_inverse_and_condition_flag_routes_preserved"] = True
    alternate_codes = codes if (halfsteps or {"exposure-alt-commit23", "exposure-alt-commit23-v2"} & set(features)) else STOCK_CODES
    for index, code in enumerate(alternate_codes):
        if alternate_commit(candidate, index) != {"compact_code": code, "cached_index": index}:
            raise AssertionError(("alternate commit route changed", index, code))
    checks["alternate_context_commit_cases"] = len(alternate_codes)
    aeb = AebMachine(candidate)
    spacing = 20 if "aeb-20" in features else 13 if "aeb-13" in features else 10
    bracket_offsets = ((0, 0, 0), (0, -3, 3), (0, -7, 7), (0, -spacing, spacing))
    aeb_cases = 0
    compounded = []
    for base in (codes if symmetric else STOCK_CODES):
        for selection in range(4):
            for frame in range(3):
                applied = aeb.apply(selection, frame, base)["applied_compact_code"]
                expected = base + bracket_offsets[selection][frame]
                if applied != expected or not -128 <= expected <= 127:
                    raise AssertionError((base, selection, frame, applied, expected))
                aeb_cases += 1
                compounded.append(applied)
    for frame in (3, 127, 255):
        if aeb.apply(3, frame)["applied_compact_code"] != 0:
            raise AssertionError("AEB frame counter guard changed")
    checks["aeb_compensation_cases"] = aeb_cases
    checks["aeb_combined_compact_range"] = [min(compounded), max(compounded)]
    durations = [30, 60, 300, 3600 if "auto-off-60m" in features else 1800]
    timer = []
    for index, seconds in enumerate(durations):
        active, configured = auto_off_set(candidate, index)
        inverse = auto_off_get(candidate, seconds)
        units = timer_units(candidate, seconds)
        if (active, configured, inverse, units) != (seconds, seconds, index, (seconds + 29) // 30):
            raise AssertionError((index, active, configured, inverse, units))
        timer.append({"index": index, "seconds": seconds, "timer_units": units})
    checks["auto_off_routes"] = timer
    old, new = Harness(stock), Harness(candidate)
    cases = []
    for selection in range(2, 9):
        for region in (0, 1):
            for quality_argument in (0, 1):
                for scene_predicate in (0, 1):
                    before = old.selected_rate(selection, region, quality_argument, scene_predicate)
                    after = new.selected_rate(selection, region, quality_argument, scene_predicate)
                    should_change = ("video-rate95" in features and before["format_code"] == 0
                                     and (region == 0 or scene_predicate == 1))
                    expected = 95000 if should_change else before["nominal_rate_kbit_s"]
                    if after["nominal_rate_kbit_s"] != expected:
                        raise AssertionError((before, after, expected))
                    cases.append({"selection": selection, "region_flag": region,
                                  "quality_argument": quality_argument, "scene_predicate_stub": scene_predicate,
                                  "rate_kbit_s": after["nominal_rate_kbit_s"]})
    checks["video_selector_cases"] = len(cases)
    checks["video_pipeline_cases"] = [new.pipeline(region) for region in (0, 1)]
    duration_states = [(selection, None, False) for selection in range(2, 9)]
    duration_states += [(8, hs, special) for hs in range(4) for special in (False, True)]
    duration_cases = 0
    # Use fresh harnesses so a previous stub outcome cannot leak into this test.
    duration_stock, duration_new = Harness(stock), Harness(candidate)
    for selection, hs, special in duration_states:
        for region in (0, 1):
            before = cap_and_consumer(duration_stock, selection, hs, special, region)
            after = cap_and_consumer(duration_new, selection, hs, special, region)
            unchanged_hs = special and before["format_code"] in (9, 10, 11)
            expected = (3600 if "movie-defaultcap-3600" in features and not unchanged_hs
                        else before["selector_seconds"])
            if after["selector_seconds"] != expected:
                raise AssertionError((before, after, expected))
            duration_cases += 1
    checks["duration_selector_and_min_consumer_states"] = duration_cases
    if "ui-lab-label" in features:
        if string_at(candidate, 0x0079EB60) != "Firmware POC v16":
            raise AssertionError("Identifying firmware label bytes do not match")
        checks["identifying_string_bytes_present"] = True
    if "auto-off-60m" in features:
        pointer = struct.unpack_from("<I", candidate, 0x007573C4 - MAIN_BASE)[0]
        if string_at(candidate, pointer) != "60 min":
            raise AssertionError("Auto-off selectable row does not point to60min text")
        checks["auto_off_text_pointer_present"] = True
    return {"scope": "instructions from the actual combined image; synthetic state and explicit scene-predicate stub",
            "checks": checks, "camera_accessed": False,
            "combined_image_boot_verified": False, "physical_exposure_or_video_measured": False,
            "active_camera_menu_rendering_verified": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-main", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    catalog = load_catalog()
    if args.profile not in catalog["profiles"]:
        parser.error("Unknown pinned profile")
    profile = catalog["profiles"][args.profile]
    image = args.candidate.read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    if digest != profile["output_sha256"]:
        parser.error("Candidate is not the exact pinned profile")
    parsed, _ = records(decode(image))
    features = resolve_features(catalog, profile["features"])
    report = probe(args.stock_main.read_bytes(), parsed[0].payload, features)
    report.update({"profile": args.profile, "features": features, "candidate_sha256": digest})
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"profile": args.profile, "candidate_sha256": digest,
                      "local_combined_instruction_checks_passed": True}))


if __name__ == "__main__":
    main()
