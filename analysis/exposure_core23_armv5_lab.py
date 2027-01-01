"""Avoid a new-ISA assumption in the ordinary +/-23 compensation core.

The first isolated core used MOVW for2333, an ARMv6T2/v7 instruction absent
from ARM926. This distinct candidate uses a stock-form PC-relative LDR into
an original literal in its owned setter block. No prior candidate pin changes.
All complete calls below explicitly select the Unicorn ARM926 CPU model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs
from unicorn import UcError, UC_ERR_INSN_INVALID
from unicorn.arm_const import UC_CPU_ARM_926

from exposure_core23_lab import entries as previous_entries, index_route
from exposure_display_probe import patch
from exposure_full_call_lab import get_full, set_full
from exposure_symmetric23_lab import CODES, MAIN_BASE, MAIN_SHA256, SETTER_START, VALUES


LITERAL = 0x0010BDA4  # After76-byte setter and32-byte ordinary-index normalizer.
GETTER_LOAD = 0x0010B4F4
OUTPUT_SHA256 = "481fde4c8ee8c7ff439c20a832ecfad6305b2fd6cfa9e99cfbb6993f2f188d22"


def entries(image: bytes) -> tuple:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    displacement = LITERAL - (GETTER_LOAD + 8)
    if not 0 <= displacement <= 0xFFF:
        raise ValueError("Literal outside ARM LDR immediate range")
    load = struct.pack("<I", 0xE59F0000 | displacement)
    result = []
    for address, before, after in previous_entries(image):
        if address == SETTER_START:
            block = bytearray(bytes.fromhex(after))
            offset = LITERAL - SETTER_START
            assert block[offset:offset + 4] == bytes.fromhex("0000a0e1")
            block[offset:offset + 4] = struct.pack("<I", 2333)
            after = block.hex()
        elif address == GETTER_LOAD:
            after = load.hex()
        result.append((address, before, after))
    return tuple(result)


def instruction_audit(image: bytes) -> list[dict]:
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    # Exclude literal words; only these ranges contain newly generated code.
    ranges = ((SETTER_START, SETTER_START + 68),
              (SETTER_START + 76, SETTER_START + 104),
              (GETTER_LOAD, GETTER_LOAD + 4),
              (0x00174960, 0x00174964))
    allowed = {"ldr", "ldrsb", "mov", "moveq", "mvn", "mvneq", "subhi",
               "add", "cmp", "cmn", "b", "beq", "blo"}
    result = []
    for start, end in ranges:
        decoded = list(decoder.disasm(image[start - MAIN_BASE:end - MAIN_BASE], start))
        assert len(decoded) * 4 == end - start
        for instruction in decoded:
            if instruction.mnemonic not in allowed:
                raise AssertionError((hex(instruction.address), instruction.mnemonic))
            result.append({"address": hex(instruction.address), "mnemonic": instruction.mnemonic,
                           "operands": instruction.op_str})
    return result


def probe(image: bytes) -> tuple[bytes, dict]:
    candidate = patch(image, entries(image))
    old = patch(image, previous_entries(image))
    old_failed = False
    try:
        get_full(old, 23, cpu_model=UC_CPU_ARM_926)
    except UcError as error:
        if error.errno != UC_ERR_INSN_INVALID:
            raise
        old_failed = True
    if not old_failed:
        raise AssertionError("ARM926 negative control unexpectedly accepted the old MOVW path")
    rows = []
    for value, code in zip(VALUES, CODES):
        changed = set_full(candidate, value, cpu_model=UC_CPU_ARM_926)
        read = get_full(candidate, code, cpu_model=UC_CPU_ARM_926)
        assert changed["status"] == 0 and changed["state_code"] == code
        assert read["value"] == value
        rows.append({"request_and_getter_value": value, "compact_code": code})
    for value in (-32768, -2334, -2000, -1, 1, 500, 2000, 2334, 32767):
        assert set_full(candidate, value, cpu_model=UC_CPU_ARM_926)["status"] == -1
    for code in range(-128, 128):
        normalized = 20 if code == 23 else -20 if code == -23 else code
        assert index_route(candidate, code, cpu_model=UC_CPU_ARM_926) == index_route(image, normalized, cpu_model=UC_CPU_ARM_926)
        assert index_route(candidate, code, flash=True, cpu_model=UC_CPU_ARM_926) == index_route(image, code, flash=True, cpu_model=UC_CPU_ARM_926)
    audit = instruction_audit(candidate)
    return candidate, {
        "variant": "exposure-core23-armv5-lab",
        "scope": "complete native PTP calls and index routes under explicit ARM926 emulator CPU",
        "emulator_cpu_model": "ARM926",
        "actual_camera_main_cpu_identity_established": False,
        "new_instructions_use_stock_seen_A32_forms": True,
        "previous_MOVW_candidate_rejected_by_ARM926_negative_control": True,
        "getter_constant_load": {"instruction_address": hex(GETTER_LOAD), "form": "ldr r0,[pc,#0x8a8]",
                                 "literal_address": hex(LITERAL), "literal_value": 2333},
        "all13_complete_ptp_calls_pass": True,
        "canonical_results": rows,
        "all256_ordinary_index_and_condition_flag_routes_pass": True,
        "all256_flash_index_and_condition_flag_routes_match_stock": True,
        "invalid_input_samples_rejected": True,
        "generated_instruction_audit": audit,
        "changed_main_payload_bytes": sum(a != b for a, b in zip(image, candidate)),
        "candidate_main_sha256": hashlib.sha256(candidate).hexdigest(),
        "external_call_stubs_used": False,
        "installed_on_camera": False, "physical_exposure_verified": False,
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
                   "purpose": "UNFLASHED isolated ordinary +/-2333 core using ARM926-compatible stock instruction forms",
                   "patches": [{"offset": hex(a - MAIN_BASE), "expected": b, "replacement": c}
                               for a, b, c in entries(image)]}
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
