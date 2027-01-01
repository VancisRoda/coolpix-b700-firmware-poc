"""Compare the B700 V1.6 default movie-duration selector and its min consumer.

This is an offline experiment, not proof of extended recording. File-size,
temperature, encoder, buffer and additional timing limits remain unresolved.
Requires the exact official decoded main.payload and Unicorn. No camera access.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_LR

from video_bitrate_lab import Harness, HS_STATE, RETURN, literal_users
from video_mode_scan import MAIN_BASE, MAIN_SHA256


CAP_FUNCTION = 0x0014A85C
CAP_LITERAL = 0x0014AB30
CAP_STOCK = 1740
CAP_PROPOSED = 3600
ESTIMATES = (0, 10, 434, 435, 869, 870, 1739, 1740, 1741, 2000, 3599, 3600, 4000)


def configure(harness: Harness, standard_selection: int, hs_selection: int | None,
              hs_special: bool, region: int):
    harness.state(standard_selection, region)
    if hs_selection is not None:
        harness.uc.mem_write(HS_STATE, bytes([hs_selection, 1, int(hs_special), 0]))


def cap_and_consumer(harness: Harness, standard_selection: int,
                     hs_selection: int | None, hs_special: bool, region: int) -> dict:
    configure(harness, standard_selection, hs_selection, hs_special, region)
    harness.run(0x00148DC0)
    code = harness.uc.reg_read(UC_ARM_REG_R0)
    harness.uc.reg_write(UC_ARM_REG_LR, RETURN)
    harness.run(CAP_FUNCTION)
    cap = harness.uc.reg_read(UC_ARM_REG_R0)
    results = []
    for estimate in ESTIMATES:
        harness.uc.reg_write(UC_ARM_REG_R4, estimate)
        harness.run(0x0014A9C0, 0x000CF508)
        after = harness.uc.reg_read(UC_ARM_REG_R4)
        if after != min(estimate, cap):
            raise AssertionError("Unexpected duration-consumer comparison result")
        results.append({"estimated_seconds_input": estimate,
                        "capped_seconds_output": after})
    return {"standard_selection_byte": standard_selection,
            "hs_selection_byte": hs_selection, "hs_special_path": hs_special,
            "region_flag": region, "format_code": code,
            "selector_seconds": cap, "consumer_boundaries": results}


def probe(image: bytes) -> dict:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    if struct.unpack_from("<I", image, CAP_LITERAL - MAIN_BASE)[0] != CAP_STOCK:
        raise AssertionError("Unexpected default movie-cap literal")
    users = literal_users(image, CAP_LITERAL)
    if users != ["0x0014a8a0"]:
        raise AssertionError(f"Unexpected cap-literal consumers: {users}")
    modified = bytearray(image)
    struct.pack_into("<I", modified, CAP_LITERAL - MAIN_BASE, CAP_PROPOSED)
    stock, proposed = Harness(image), Harness(bytes(modified))
    states = [(selected, None, False) for selected in range(2, 9)]
    states += [(8, hs, special) for hs in range(4) for special in (False, True)]
    cases = []
    for standard, hs, special in states:
        for region in (0, 1):
            old = cap_and_consumer(stock, standard, hs, special, region)
            new = cap_and_consumer(proposed, standard, hs, special, region)
            special_cap = hs is not None and special and old["format_code"] in (9, 10, 11)
            if special_cap:
                if old["selector_seconds"] != new["selector_seconds"]:
                    raise AssertionError("Special HS table cap unexpectedly changed")
            elif (old["selector_seconds"], new["selector_seconds"]) != (1740, 3600):
                raise AssertionError("Default duration cap did not change as expected")
            cases.append({"stock": old, "proposed": new,
                          "uses_unchanged_special_hs_table": special_cap})
    return {"scope": "offline duration selector and min consumer with synthetic state",
            "main_sha256": MAIN_SHA256,
            "changed_literal_address": hex(CAP_LITERAL), "literal_loads": users,
            "tested_selector_states": len(cases),
            "tested_min_consumer_boundaries_per_state": len(ESTIMATES),
            "cases": cases, "special_hs_table_changed": False,
            "hs_code12_uses_shared_default_and_changes": True,
            "complete_recording_stop_path_emulated": False,
            "four_gb_limit_changed": False,
            "thermal_limit_changed": False,
            "physical_long_recording_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    output = json.dumps(probe(args.main.read_bytes()), indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
