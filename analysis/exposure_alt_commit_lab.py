"""Probe the context-0x20 alternate ordinary-compensation commit branch.

That branch overwrites the compact value after the generic menu setter using
a second thirteen-entry int32 code table. This companion changes only that
table's endpoints. Which retail shooting modes select context0x20 is still
unmapped. No camera or firmware installation is involved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R4

from exposure_display_probe import patch
from ptp_emulate import MAIN_SHA256, STATE_BYTE, arm, signed_byte


TABLE = 0x0074D128
STATE = 0xC1C005FC
INDEX = STATE + 0x99
CACHED_INDEX = 0xC1C08D05
ENTRIES = ((TABLE, "14000000", "17000000"),
           (TABLE + 48, "ecffffff", "e9ffffff"))
OUTPUT_SHA256 = "900710dde45381312a179c5b6d1d7312582b78ea3ff1efa1342a4e8ace3dd0d0"
STOCK_CODES = (20, 17, 13, 10, 7, 3, 0, -3, -7, -10, -13, -17, -20)
NEW_CODES = (23,) + STOCK_CODES[1:-1] + (-23,)


def commit(image: bytes, index: int) -> dict:
    uc = arm(image)
    uc.reg_write(UC_ARM_REG_R4, STATE)
    uc.mem_write(INDEX, bytes([index]))
    uc.mem_write(STATE_BYTE, b"\x5a")
    uc.mem_write(CACHED_INDEX, b"\x5a")
    # This is the full selected branch, including its real memcpy. Stop before
    # the subsequent persistence/control calls, not a synthetic return.
    uc.emu_start(0x001D1934, 0x001D195C, count=2000)
    assert uc.reg_read(UC_ARM_REG_PC) == 0x001D195C
    return {"compact_code": signed_byte(uc.mem_read(STATE_BYTE, 1)[0]),
            "cached_index": uc.mem_read(CACHED_INDEX, 1)[0]}


def probe(image: bytes) -> tuple[bytes, dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    candidate = patch(image, ENTRIES)
    rows = []
    for index, (stock_code, new_code) in enumerate(zip(STOCK_CODES, NEW_CODES)):
        original = commit(image, index)
        changed = commit(candidate, index)
        assert original == {"compact_code": stock_code, "cached_index": index}
        assert changed == {"compact_code": new_code, "cached_index": index}
        rows.append({"index": index, "stock_compact_code": stock_code, "candidate_compact_code": new_code})
    return candidate, {
        "variant": "exposure-alt-commit23-lab",
        "scope": "native selected context0x20 commit branch including real52-bytecopy",
        "ordinary_generic_setter_may_be_overwritten_in_context0x20": True,
        "selected_branch": ["0x1d1934", "0x1d195c"],
        "context_test": "0x1d192c cmp r0,#0x20",
        "alternate_code_table": hex(TABLE),
        "actual_retail_modes_for_context0x20_mapped": False,
        "external_call_stubs_used": False,
        "rows": rows,
        "other_eleven_values_and_cached_indices_unchanged": True,
        "changed_main_payload_bytes": 2,
        "main_candidate_sha256": hashlib.sha256(candidate).hexdigest(),
        "installed_on_camera": False,
        "physical_exposure_verified": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    image = args.main.read_bytes()
    _candidate, result = probe(image)
    if args.journal:
        journal = {"target": "COOLPIX B700 official V1.6 firmware.bin",
                   "purpose": "UNFLASHED companion: context0x20 alternate ordinary-compensation table endpoints +/-23",
                   "patches": [{"offset": hex(a - 0xC0000), "expected": b, "replacement": c}
                               for a, b, c in ENTRIES]}
        if OUTPUT_SHA256:
            journal["expected_output_sha256"] = OUTPUT_SHA256
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
