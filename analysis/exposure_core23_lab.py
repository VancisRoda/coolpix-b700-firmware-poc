"""Isolate the +/-23 ordinary-compensation control experiment from flash UI.

The historical symmetric23 candidate modified a shared inverse-conversion
body and several unproven text/overlay paths. This new candidate keeps those
stock. Only the ordinary index getter entry is detoured through an original
normalizer in space freed by the new setter; the flash entry keeps its stock
shared body. Actual Nikon RAM widget labels are a separate runtime feature.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R3)

from exposure_display_probe import patch
from exposure_full_call_lab import arm_with_cpu, get_full, set_full
from exposure_symmetric23_lab import (CODES, COMPACT_TABLE, SETTER_START, VALUES,
                                      branch, entries as old_entries, setter_code)
from ptp_emulate import (MAIN_BASE, MAIN_SHA256, WORK_BASE, arm, display_index,
                         menu_index_to_code)


NORMALIZER = SETTER_START + 76
SHARED_INVERSE = 0x00174968
ORDINARY_ENTRY = 0x00174960
FLASH_ENTRY = 0x00174A28
CORE_OUTPUT_SHA256 = "7a676b94b6a78c3b4c97e5e3ad89e686c664683edf241dfcdc610221bcfe74fd"
KEEP_STOCK = {
    0x001749A4, 0x001749BC,  # Shared inverse body used by flash compensation.
    0x0022E7BC, 0x0022E7C4, 0x0022E7CC,  # Unproven/flash overlay selector.
    0x0079DEB8, 0x007B0D1E, 0x007B0DA0, 0x007BCE40,
    0x0079DF26, 0x007B0D8C, 0x007B0E18, 0x007BCEAE,
}


def normalizer() -> bytes:
    """Preserve every register except the stock getter's r0/r1 scratch pair."""
    return b"".join(struct.pack("<I", word) for word in (
        0xE59F1014,  # ldr r1,[pc,#20]: state literal at +28
        0xE1D109DB,  # ldrsb r0,[r1,#0x9b]
        0xE3500017,  # cmp r0,#23
        0x03A00014,  # moveq r0,#20
        0xE3700017,  # cmn r0,#23
        0x03E00013,  # mvneq r0,#19: -23 -> -20
        branch(NORMALIZER + 24, SHARED_INVERSE),
        0xC1C005FC,
    ))


def entries(image: bytes) -> tuple:
    original = old_entries(image)
    result = []
    for address, before, after in original:
        if address in KEEP_STOCK:
            continue
        if address == SETTER_START:
            body = bytearray(bytes.fromhex(after))
            emitted = normalizer()
            start = NORMALIZER - SETTER_START
            assert body[start:start + len(emitted)] == struct.pack("<I", 0xE1A00000) * (len(emitted) // 4)
            body[start:start + len(emitted)] = emitted
            after = body.hex()
        result.append((address, before, after))
    result.append((ORDINARY_ENTRY, image[ORDINARY_ENTRY - MAIN_BASE:ORDINARY_ENTRY - MAIN_BASE + 4].hex(),
                   struct.pack("<I", branch(ORDINARY_ENTRY, NORMALIZER)).hex()))
    return tuple(result)


def index_route(image: bytes, code: int, flash: bool = False, *, cpu_model: int | None = None) -> tuple[int, int]:
    uc = arm_with_cpu(image, cpu_model)
    literal = 0x00174BB8 if flash else 0x00174BB4
    pointer = struct.unpack_from("<I", image, literal - MAIN_BASE)[0]
    state = pointer + (0x2D if flash else 0x9B)
    uc.mem_write(state, bytes([code & 0xFF]))
    uc.reg_write(UC_ARM_REG_R2, 0xA0000002)
    uc.reg_write(UC_ARM_REG_R3, 0xA0000003)
    uc.reg_write(UC_ARM_REG_LR, WORK_BASE + 0x4000)
    uc.emu_start(FLASH_ENTRY if flash else ORDINARY_ENTRY, WORK_BASE + 0x4000, count=1000)
    assert uc.reg_read(UC_ARM_REG_PC) == WORK_BASE + 0x4000
    assert uc.reg_read(UC_ARM_REG_R2) == 0xA0000002
    assert uc.reg_read(UC_ARM_REG_R3) == 0xA0000003
    return uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_CPSR) & 0xF0000000


def probe(image: bytes) -> tuple[bytes, dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    candidate = patch(image, entries(image))
    for code in range(-128, 128):
        expected = 20 if code == 23 else -20 if code == -23 else code
        assert index_route(candidate, code) == index_route(image, expected)
        assert index_route(candidate, code, flash=True) == index_route(image, code, flash=True)
    rows = []
    for index, (value, code) in enumerate(zip(VALUES, CODES)):
        written = set_full(candidate, value)
        read = get_full(candidate, code)
        assert written["status"] == 0 and written["state_code"] == code
        assert read["value"] == value
        assert menu_index_to_code(candidate, index) == code
        assert display_index(candidate, code) == index
        rows.append({"request_and_getter_value": value, "compact_code": code, "menu_index": index})
    for address in KEEP_STOCK:
        length = 8 if address >= 0x00700000 else 4
        assert candidate[address - MAIN_BASE:address - MAIN_BASE + length] == image[address - MAIN_BASE:address - MAIN_BASE + length]
    legacy = patch(image, old_entries(image))
    regressions = []
    for code in (-23, -20, 0, 20, 23):
        stock_route = index_route(image, code, flash=True)
        legacy_route = index_route(legacy, code, flash=True)
        core_route = index_route(candidate, code, flash=True)
        assert core_route == stock_route
        regressions.append({"flash_compact_code": code, "stock_index": stock_route[0],
                            "historical_symmetric23_index": legacy_route[0],
                            "isolated_core_index": core_route[0]})
    assert regressions[1]["historical_symmetric23_index"] == 6
    assert regressions[3]["historical_symmetric23_index"] == 6
    return candidate, {
        "variant": "exposure-symmetric23-core-lab",
        "scope": "ordinary PTP/menu control only; active Nikon widget labels handled separately",
        "official_main_sha256": MAIN_SHA256,
        "candidate_main_sha256": hashlib.sha256(candidate).hexdigest(),
        "changed_main_payload_bytes": sum(a != b for a, b in zip(image, candidate)),
        "ordinary_inverse_entry": hex(ORDINARY_ENTRY),
        "new_normalizer_within_rewritten_setter_block": hex(NORMALIZER),
        "normalizer_bytes": 32,
        "shared_inverse_body_kept_stock": True,
        "all_256_flash_code_index_and_condition_flag_routes_match_stock": True,
        "all_256_ordinary_code_routes_match_stock_except_new23_aliases": True,
        "r2_r3_preserved_by_ordinary_and_flash_inverse_calls": True,
        "raw_main_text_and_overlay_paths_kept_stock": True,
        "historical_symmetric23_flash_inverse_regression": regressions,
        "full_ptp_function_roundtrips": rows,
        "legacy_codes20_still_not_migrated_in_ptp_getter": True,
        "actual_nikon_ram_widget_labels_changed": False,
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
                   "purpose": "UNFLASHED ordinary +/-2333 control-core; shared flash inverse and raw text kept stock",
                   "patches": [{"offset": hex(a - MAIN_BASE), "expected": b, "replacement": c}
                               for a, b, c in entries(image)]}
        if CORE_OUTPUT_SHA256:
            journal["expected_output_sha256"] = CORE_OUTPUT_SHA256
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
