"""Unflashed ordinary +/-3 EV control scale in thirteen half-EV positions.

Replaces the third-EV scale; no extra menu positions, retained-state migration,
flash-compensation edits, appended sections or physical exposure claims.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                               UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP,
                               UC_CPU_ARM_926)

from exposure_core23_lab import index_route
from exposure_display_probe import patch
from exposure_full_call_lab import arm_with_cpu, get_full, set_full
from exposure_symmetric23_lab import (COMPACT_TABLE, DESCRIPTOR, SETTER_END,
                                      SETTER_START, branch, setter_code)
from exposure_ui_ram_lab import DATA_BASE, INDEX_BYTE, TEXTS, WIDGET
from menu_runtime_ui_lab import ui_arm
from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK, STATE_BYTE, WORK_BASE, signed_byte
from runtime_sections import SECTIONS, extract_sections


VALUES = tuple(range(3000, -3001, -500))
CODES = tuple(range(30, -31, -5))
STOCK_CODES = (20, 17, 13, 10, 7, 3, 0, -3, -7, -10, -13, -17, -20)
STOCK_VALUES = (2000, 1666, 1333, 1000, 666, 333, 0, -333, -666, -1000, -1333, -1666, -2000)
NEW_TEXTS = ("-3.0", "-2.5", "-2.0", "-1.5", "-1.0", "-0.5", " 0.0",
             "+0.5", "+1.0", "+1.5", "+2.0", "+2.5", "+3.0")
INVERSE = SETTER_START + 76
ORDINARY_ENTRY = 0x174960
GETTER_ENTRY = 0x10B428
ALTERNATE_TABLE = 0x74D128
FLASH_COMPACT_TABLE = 0x748B3E
OUTPUT_SHA256 = "ed73dd5180514623c65847fb29cf51eada91d0d8ca8d3dce457018cce7ebafe3"
RETURN = WORK_BASE + 0x4000
STATE = 0xC1C005FC


def inverse_code() -> bytes:
    """Original bounded A32 lookup using only the stock r0/r1 scratch pair."""
    # Resolve a new index, then map it to the corresponding stock compact
    # code and enter the unchanged shared inverse. This preserves the stock
    # ordinary flags for each corresponding position, including zero, while
    # flash continues to enter that shared body directly with its own state.
    # The separate original flash compact array is read only, never modified.
    words = [0xE59F1044, 0xE1D109DB, 0xE260001E, 0xE3A01000,
             0xE3500000, branch(INVERSE + 20, INVERSE + 44, 0),
             0xE2400005, 0xE2811001, 0xE351000D,
             branch(INVERSE + 36, INVERSE + 16, 3),
             0xE3A01006, 0xE3510006, 0x03A00000,
             branch(INVERSE + 52, INVERSE + 68, 0),
             0x82411001, 0xE59F000C, 0xE19000D1,
             0xE59F1000, branch(INVERSE + 72, 0x174968),
             STATE, FLASH_COMPACT_TABLE]
    return struct.pack("<21I", *words)


def getter_code() -> bytes:
    # The outer PTP function already saved its return and dispatcher state.
    # Calling the ordinary inverse yields an index; both paths use this same
    # scale. Invalid/legacy off-grid compact values select the zero position.
    return struct.pack("<6I", branch(GETTER_ENTRY, ORDINARY_ENTRY) | 0x01000000,
                       0xE59F1008, 0xE7910100, 0xE5840000,
                       branch(GETTER_ENTRY + 16, 0x10BA4C), DESCRIPTOR)


def main_entries(main: bytes) -> tuple:
    if hashlib.sha256(main).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    setter = bytearray(setter_code())
    inverse = inverse_code()
    if len(setter) != 172 or len(inverse) > 96:
        raise AssertionError("Original owned setter block is insufficient")
    setter[76:76 + len(inverse)] = inverse
    compact = CODES[:6] + CODES[7:]
    spans = [(SETTER_START, bytes(setter)),
             (GETTER_ENTRY, getter_code()),
             (ORDINARY_ENTRY, struct.pack("<I", branch(ORDINARY_ENTRY, INVERSE))),
             (0x745D2A, struct.pack("<13i", *VALUES)),
             (DESCRIPTOR, struct.pack("<13i", *VALUES)),
             (COMPACT_TABLE, bytes(value & 0xFF for value in compact)),
             # An unchanged full-span contract protects this read dependency
             # against a future independently valid flash-scale modification.
             (FLASH_COMPACT_TABLE, main[FLASH_COMPACT_TABLE - MAIN_BASE:FLASH_COMPACT_TABLE - MAIN_BASE + 12]),
             (ALTERNATE_TABLE, struct.pack("<13i", *CODES))]
    return tuple((address, main[address - MAIN_BASE:address - MAIN_BASE + len(after)].hex(), after.hex())
                 for address, after in spans)


def widget_patches(data: bytes) -> list[dict]:
    result = []
    for row, (old, new) in enumerate(zip(TEXTS, NEW_TEXTS)):
        address = WIDGET + 20 * row + 10
        offset = address - DATA_BASE
        if data[offset:offset + 4] != old.encode("ascii"):
            raise ValueError("Actual Nikon widget row differs")
        if old != new:
            result.append({"offset": hex(offset), "expected": old.encode().hex(),
                           "replacement": new.encode().hex()})
    return result


def journal(main: bytes, data: bytes) -> dict:
    result = {"target": "COOLPIX B700 exact official V1.6 firmware.bin",
            "purpose": "UNFLASHED ordinary +/-3 EV half-step replacement scale, thirteen positions, real ASCII widget",
            "domain": "multi", "input_main_sha256": MAIN_SHA256,
            "input_runtime_data_sha256": SECTIONS["data"]["expanded_sha256"],
            "components": [
                {"domain": "main", "patches": [
                    {"offset": hex(a - MAIN_BASE), "expected": b, "replacement": c}
                    for a, b, c in main_entries(main)]},
                {"domain": "runtime.data", "input_sha256": SECTIONS["data"]["expanded_sha256"],
                 "patches": widget_patches(data)}],
            "retained_state_migrated": False, "physical_exposure_verified": False,
            "hardware_tested": False}
    if OUTPUT_SHA256:
        result["expected_output_sha256"] = OUTPUT_SHA256
    return result


def generic_commit(main: bytes, index: int, *, flash: bool = False) -> dict:
    uc = arm_with_cpu(main, UC_CPU_ARM_926)
    pointer = struct.unpack_from("<I", main, (0x174BB8 if flash else 0x174BB4) - MAIN_BASE)[0]
    address = pointer + (0x2D if flash else 0x9B)
    uc.mem_write(address, b"\x5a")
    uc.reg_write(UC_ARM_REG_R0, index)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x174A34 if flash else 0x1749FC, RETURN, count=1000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN or uc.reg_read(UC_ARM_REG_SP) != STACK:
        raise AssertionError("Native generic menu commit did not return")
    return {"compact_code": signed_byte(uc.mem_read(address, 1)[0]),
            "condition_flags": uc.reg_read(UC_ARM_REG_CPSR) & 0xF0000000}


def alternate_commit(main: bytes, index: int) -> dict:
    uc = arm_with_cpu(main, UC_CPU_ARM_926)
    uc.reg_write(UC_ARM_REG_R4, STATE)
    uc.mem_write(INDEX_BYTE, bytes([index]))
    uc.mem_write(STATE_BYTE, b"\x5a")
    uc.mem_write(0xC1C08D05, b"\x5a")
    uc.emu_start(0x1D1934, 0x1D195C, count=2000)
    if uc.reg_read(UC_ARM_REG_PC) != 0x1D195C:
        raise AssertionError("Native alternate commit failed to reach its persistence handoff")
    return {"compact_code": signed_byte(uc.mem_read(STATE_BYTE, 1)[0]),
            "cached_index": uc.mem_read(0xC1C08D05, 1)[0]}


def descriptor_case(main: bytes) -> list[int]:
    uc = arm_with_cpu(main, UC_CPU_ARM_926)
    output = WORK_BASE + 0x5400
    uc.reg_write(UC_ARM_REG_R5, output)
    # Full selected descriptor case, including the real 52-byte copy. The
    # surrounding descriptor dispatch/prologue is not claimed by this probe.
    uc.emu_start(0x10AE40, 0x10B120, count=2000)
    if uc.reg_read(UC_ARM_REG_PC) != 0x10B120:
        raise AssertionError("Native descriptor case did not reach its common return")
    pointer = int.from_bytes(uc.mem_read(output + 12, 4), "little")
    count = int.from_bytes(uc.mem_read(output + 16, 4), "little")
    if count != 13:
        raise AssertionError("Native PTP descriptor count differs")
    return list(struct.unpack("<13i", bytes(uc.mem_read(pointer, 52))))


def widget(main: bytes, data: bytes, index: int) -> dict:
    uc = ui_arm(main, data)
    uc.mem_write(INDEX_BYTE, bytes([index & 0xFF]))
    result = {}

    def observe(emulator, address, _size, _user):
        if address == 0x230F74:
            pointer = emulator.reg_read(UC_ARM_REG_R2)
            result.update({"selected_text": bytes(emulator.mem_read(pointer, 10)).split(b"\0", 1)[0].decode("ascii"),
                           "glyph_fields": [emulator.reg_read(UC_ARM_REG_R4), emulator.reg_read(UC_ARM_REG_R7)]})
        if address in (0x230F78, 0x230F84):
            result["matching_row"] = address == 0x230F78
            if result["matching_row"]:
                result["formatted_text"] = bytes(emulator.mem_read(STACK, 10)).split(b"\0", 1)[0].decode("ascii")
                if result["selected_text"] != result["formatted_text"]:
                    raise AssertionError("Native widget formatter returned a different label")
            emulator.emu_stop()

    uc.hook_add(UC_HOOK_CODE, observe)
    uc.emu_start(0x230F2C, 0x230F88, count=10_000)
    if "matching_row" not in result:
        raise AssertionError("Native widget route failed to reach a known exit")
    return result


def incoming(main: bytes, start: int, end: int) -> list[dict]:
    result = []
    for offset in range(0x1800, 0x640B9C, 4):
        word = struct.unpack_from("<I", main, offset)[0]
        if word & 0x0E000000 != 0x0A000000:
            continue
        address = MAIN_BASE + offset
        displacement = word & 0xFFFFFF
        if displacement & 0x800000:
            displacement -= 0x1000000
        target = (address + 8 + displacement * 4) & 0xFFFFFFFF
        if start <= target < end and not start <= address < end:
            result.append({"source": hex(address), "target": hex(target)})
    return result


def exhaustive_setter(candidate: bytes) -> dict:
    uc = arm_with_cpu(candidate, UC_CPU_ARM_926)
    lookup = dict(zip(VALUES, CODES))
    regs = (UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
            UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP)
    saved = {reg: uc.reg_read(reg) for reg in regs}
    accepted = []
    for value in range(-32768, 32768):
        uc.mem_write(STATE_BYTE, b"\x5a")
        uc.reg_write(UC_ARM_REG_R2, value & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_R4, 0)
        uc.reg_write(UC_ARM_REG_LR, RETURN)
        uc.emu_start(SETTER_START, 0x10BEE0, count=1000)
        if uc.reg_read(UC_ARM_REG_PC) != 0x10BEE0:
            raise AssertionError("Setter slice reached an unexpected exit")
        status = uc.reg_read(UC_ARM_REG_R4)
        raw = uc.mem_read(STATE_BYTE, 1)[0]
        if (status, raw) != ((0, lookup[value] & 0xFF) if value in lookup else (0xFFFFFFFF, 0x5A)):
            raise AssertionError((value, status, raw))
        if value in lookup:
            accepted.append(value)
    if any(uc.reg_read(reg) != value for reg, value in saved.items()):
        raise AssertionError("Setter slice changed a preserved register")
    return {"signed16_inputs_executed": 65536, "accepted_values": accepted,
            "invalid_values_rejected_without_state_write": 65523,
            "r5_through_r12_and_stack_preserved": True}


def instruction_audit(main: bytes) -> list[dict]:
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    allowed = {"ldr", "ldrsb", "mov", "moveq", "mvn", "subhi", "sub", "add", "cmp",
               "rsb", "b", "beq", "blo", "bl", "bx", "bxeq", "str"}
    result = []
    for start, length in ((SETTER_START, 68), (INVERSE, 76), (GETTER_ENTRY, 20), (ORDINARY_ENTRY, 4)):
        decoded = list(decoder.disasm(main[start - MAIN_BASE:start - MAIN_BASE + length], start))
        if len(decoded) * 4 != length:
            raise AssertionError("Generated instruction range did not decode entirely")
        for instruction in decoded:
            if instruction.mnemonic not in allowed:
                raise AssertionError((hex(instruction.address), instruction.mnemonic))
            result.append({"address": hex(instruction.address), "mnemonic": instruction.mnemonic,
                           "operands": instruction.op_str})
    return result


def probe(main: bytes, *, exhaustive: bool = False) -> tuple[dict, dict]:
    sections, _ = extract_sections(main)
    data = sections["data"]
    spec = journal(main, data)
    candidate = patch(main, main_entries(main))
    new_data = bytearray(data)
    for item in spec["components"][1]["patches"]:
        offset = int(item["offset"], 0)
        new_data[offset:offset + 4] = bytes.fromhex(item["replacement"])
    rows = []
    if descriptor_case(candidate) != list(VALUES):
        raise AssertionError("Actual PTP descriptor case does not advertise the new scale")
    for index, (value, code) in enumerate(zip(VALUES, CODES)):
        written = set_full(candidate, value, cpu_model=UC_CPU_ARM_926)
        read = get_full(candidate, code, cpu_model=UC_CPU_ARM_926)
        generic = generic_commit(candidate, index)
        alternate = alternate_commit(candidate, index)
        native_index = index_route(candidate, code, cpu_model=UC_CPU_ARM_926)
        text = widget(candidate, bytes(new_data), index)
        original_text = widget(main, data, index)
        if (written["status"], written["state_code"], read["value"], generic["compact_code"],
                alternate["compact_code"], alternate["cached_index"], native_index[0]) != (0, code, value, code, code, index, index):
            raise AssertionError("The two commits, PTP or inverse conversions disagree")
        if text["formatted_text"] != NEW_TEXTS[12 - index] or text["glyph_fields"] != original_text["glyph_fields"]:
            raise AssertionError("Actual widget formatter and control scale disagree")
        if generic_commit(candidate, index, flash=True) != generic_commit(main, index, flash=True):
            raise AssertionError("Flash menu commit changed")
        rows.append({"index": index, "ptp_value": value, "compact_code": code,
                     "widget": text["formatted_text"], "both_commits_and_getter_agree": True})
    legacy = []
    for code in range(-128, 128):
        expected_index = CODES.index(code) if code in CODES else 6
        expected_value = code * 100 if code in CODES else 0
        expected_route = index_route(main, STOCK_CODES[expected_index], cpu_model=UC_CPU_ARM_926)
        if index_route(candidate, code, cpu_model=UC_CPU_ARM_926) != expected_route:
            raise AssertionError("Ordinary inverse yielded an unexpected default or canonical index")
        if get_full(candidate, code, cpu_model=UC_CPU_ARM_926)["value"] != expected_value:
            raise AssertionError("Complete getter disagrees for a retained byte")
        if index_route(candidate, code, flash=True, cpu_model=UC_CPU_ARM_926) != index_route(main, code, flash=True, cpu_model=UC_CPU_ARM_926):
            raise AssertionError("Flash inverse index or condition flags differ")
        if code in STOCK_CODES:
            legacy.append({"retained_compact_code": code, "candidate_ptp_value": expected_value,
                           "candidate_index": expected_index, "state_migrated": False})
    replaced_blocks = [(SETTER_START, SETTER_END), (GETTER_ENTRY, GETTER_ENTRY + 24)]
    edges = [{"block": [hex(start), hex(end)], "incoming": incoming(main, start, end)}
             for start, end in replaced_blocks]
    if any(item["incoming"] for item in edges):
        raise AssertionError("An outside direct branch enters a replaced internal block")
    if widget(candidate, bytes(new_data), 255)["matching_row"]:
        raise AssertionError("Invalid widget index unexpectedly found a row")
    invalid = (-32768, -3001, -2333, -333, -1, 1, 333, 1666, 3001, 32767)
    for value in invalid:
        if set_full(candidate, value, cpu_model=UC_CPU_ARM_926)["status"] != -1:
            raise AssertionError("Complete setter accepted an off-enumeration request")
    aliases = []
    for value, expected in ((0xFFFF0BB8, 30), (0x12340BB8, 30), (0xABCDF448, -30)):
        written = set_full(candidate, value, cpu_model=UC_CPU_ARM_926)
        if (written["status"], written["state_code"]) != (0, expected):
            raise AssertionError("Original signed16 extension was not preserved")
        aliases.append({"request_word": hex(value), "compact_code": expected})
    result = {"variant": "exposure-halfstep30-lab", "scope": "ordinary PTP/menu controls and actual RAM widget; no physical exposure or boot test",
              "input_main_sha256": MAIN_SHA256, "cpu_model": "ARM926",
              "canonical_results": rows, "native_ptp_descriptor_values": descriptor_case(candidate),
              "all256_complete_getter_and_ordinary_inverse_results_pass": True,
              "ordinary_index_flags_match_stock_corresponding_position_including_zero": True,
              "all256_flash_inverse_and_condition_flags_identical_to_stock": True,
              "all13_complete_flash_menu_commits_and_flags_identical_to_stock": True,
              "generic_menu_commit": "complete 0x1749fc through actual store/return",
              "alternate_menu_commit": "selected 0x1d1934..0x1d195c branch with actual52-bytecopy; later persistence not included",
              "widget_formatter": "actual 0x230f2c..0x230f78 with native formatter; drawing not executed",
              "retained_stock_code_observations": legacy,
              "complete_setter_invalid_samples_rejected": list(invalid),
              "complete_setter_signed16_extension_samples": aliases,
              "unsupported_retained_codes_display_zero_without_state_migration": True,
              "requires_starting_ordinary_compensation_at_zero_before_any_future_trial": True,
              "lost_scale": "original one-third-EV positions are replaced by half-EV positions",
              "generated_instruction_audit": instruction_audit(candidate),
              "incoming_direct_branch_scan": edges, "indirect_entries_excluded": False,
              "changed_main_bytes": sum(a != b for a, b in zip(main, candidate)),
              "changed_expanded_data_bytes": sum(a != b for a, b in zip(data, new_data)),
              "appended_text_or_data_bytes": 0, "flash_text_resources_changed": False,
              "instruction_or_external_call_stubs": False,
              "hardware_tested": False, "physical_exposure_verified": False}
    if exhaustive:
        result["exhaustive_setter"] = exhaustive_setter(candidate)
    return spec, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--exhaustive", action="store_true")
    args = parser.parse_args()
    spec, result = probe(args.main.read_bytes(), exhaustive=args.exhaustive)
    if args.journal:
        args.journal.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"canonical_cases": len(result["canonical_results"]),
                      "main_bytes_changed": result["changed_main_bytes"],
                      "ram_bytes_changed": result["changed_expanded_data_bytes"],
                      "flash_regressions": 0, "exhaustive": args.exhaustive}))


if __name__ == "__main__":
    main()
