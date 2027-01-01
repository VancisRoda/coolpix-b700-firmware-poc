"""Emulate a coherent, unflashed +/-23 exposure-control experiment.

The thirteen menu positions remain thirteen. This replaces their +/-2 EV
endpoints with +/-2.3 labels, +/-23 compact codes and +/-2333 PTP values.
The former +/-2000 PTP inputs are consequently no longer advertised or
accepted. Captured-image exposure, retained settings and hardware safety
remain unverified.

The new setter below is original ARM code assembled from explicit instruction
words. It fits inside the old comparison block, without a code cave or a new
entry point. Every input image is SHA-256 gated. No camera is contacted.

Run: python analysis/exposure_symmetric23_lab.py --main <official-main.payload>
Requires: unicorn; capstone is optional for the assembly listing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                               UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_R12, UC_ARM_REG_SP)

from exposure_display_probe import label_route, menu_label_route, patch
from exposure_menu_probe import capture_param_copies, image_addition
from ptp_emulate import (MAIN_BASE, MAIN_SHA256, STATE_BYTE, arm, display_index,
                         getter, menu_index_to_code, setter, signed_byte)


SETTER_START = 0x0010BD38
SETTER_END = 0x0010BDE4  # Existing zero and store branches remain in place.
DESCRIPTOR = 0x0074D244  # Aligned copy of the thirteen-value exposure table.
COMPACT_TABLE = 0x00748B32  # Twelve bytes, with zero handled separately.
VALUES = (2333, 1666, 1333, 1000, 666, 333, 0,
          -333, -666, -1000, -1333, -1666, -2333)
CODES = (23, 17, 13, 10, 7, 3, 0, -3, -7, -10, -13, -17, -23)
STOCK_CODES = (20,) + CODES[1:-1] + (-20,)
OUTPUT_SHA256 = "7fe90cc338ee31d74822fe8388c02b91614d1a7744ae12d95c4384d90518ccf8"


def branch(address: int, target: int, condition: int = 14) -> int:
    delta = target - (address + 8)
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError("Unrepresentable ARM branch")
    return (condition << 28) | 0x0A000000 | ((delta >> 2) & 0xFFFFFF)


def setter_code() -> bytes:
    """Assemble the original bounded table lookup, using only caller-saved regs.

    Entry: r2=request, r4=status. On success r0=compact code and the existing
    0x10bde8 store is used. On failure r4=-1 and the old zero/no-store exit is
    used. r4 is preserved on success; r5-r12, SP and LR are untouched.
    """
    words: list[int] = []

    def emit(word: int) -> int:
        address = SETTER_START + len(words) * 4
        words.append(word)
        return address

    descriptor_load = len(words)
    emit(0)                 # ldr r1, descriptor_literal
    emit(0xE3A00000)         # mov r0,#0
    loop = SETTER_START + len(words) * 4
    emit(0xE7913100)         # ldr r3,[r1,r0,lsl#2]
    emit(0xE1520003)         # cmp r2,r3
    found_branch = len(words)
    emit(0)                 # beq found
    emit(0xE2800001)         # add r0,r0,#1
    emit(0xE350000D)         # cmp r0,#13
    address = SETTER_START + len(words) * 4
    emit(branch(address, loop, 3))  # blo loop
    emit(0xE3E04000)         # mvn r4,#0
    address = SETTER_START + len(words) * 4
    emit(branch(address, SETTER_END))
    found = SETTER_START + len(words) * 4
    emit(0xE3500006)         # cmp r0,#6
    emit(0x03A00000)         # moveq r0,#0
    address = SETTER_START + len(words) * 4
    emit(branch(address, 0x0010BDE8, 0))  # beq existing_store
    emit(0x82400001)         # subhi r0,r0,#1: compact table omits zero
    compact_load = len(words)
    emit(0)                 # ldr r1, compact_literal
    emit(0xE19100D0)         # ldrsb r0,[r1,r0]
    address = SETTER_START + len(words) * 4
    emit(branch(address, 0x0010BDE8))
    descriptor_literal = SETTER_START + len(words) * 4
    emit(DESCRIPTOR)
    compact_literal = SETTER_START + len(words) * 4
    emit(COMPACT_TABLE)
    for index, target in ((descriptor_load, descriptor_literal), (compact_load, compact_literal)):
        address = SETTER_START + index * 4
        displacement = target - (address + 8)
        if not 0 <= displacement <= 0xFFF:
            raise AssertionError("Literal load outside ARM immediate range")
        words[index] = 0xE59F1000 | displacement
    words[found_branch] = branch(SETTER_START + found_branch * 4, found, 0)
    body = b"".join(struct.pack("<I", word) for word in words)
    if len(body) > SETTER_END - SETTER_START:
        raise AssertionError("Setter exceeds its original block")
    # NOP-fill the unreachable remainder rather than retaining stale branches.
    return body + struct.pack("<I", 0xE1A00000) * ((SETTER_END - SETTER_START - len(body)) // 4)


def entries(image: bytes) -> tuple:
    # The source gate is deliberately repeated for callers importing this module.
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected the exact official B700 V1.6 main.payload")
    code = setter_code()
    before = image[SETTER_START - MAIN_BASE:SETTER_END - MAIN_BASE]
    result = [(SETTER_START, before.hex(), code.hex())]
    # Both PTP tables use thousandths of an EV. The aligned one is also read
    # by our setter. The visible compact-code table omits its zero position.
    result += [
        (0x00745D2A, "d0070000", "1d090000"),
        (0x00745D5A, "30f8ffff", "e3f6ffff"),
        (DESCRIPTOR, "d0070000", "1d090000"),
        (DESCRIPTOR + 48, "30f8ffff", "e3f6ffff"),
        (COMPACT_TABLE, "14", "17"),
        (COMPACT_TABLE + 11, "ec", "e9"),
        # Getter: recognize +23 without changing the residual; recognize -23
        # with the original +40, then use a six-code step back to -17.
        (0x0010B480, "030050e2", "060050e3"),
        (0x0010B498, "030050e2", "060050e2"),
        (0x0010B4F4, "7d0ea0e3", "1d0900e3"),
        (0x0010BF2C, "30f8ffff", "e3f6ffff"),
        # Compact-code -> index conversion, same residual technique.
        (0x001749A4, "030050e2", "060050e3"),
        (0x001749BC, "030050e2", "060050e2"),
        # Live overlay subtracts +23; adding 46 recognizes -23.
        (0x0022E7BC, "030050e2", "060050e2"),
        (0x0022E7C4, "280090e2", "2e0090e2"),
        (0x0022E7CC, "030050e2", "060050e2"),
    ]
    for text, addresses in (
        ("+2.0", (0x0079DEB8, 0x007B0D1E, 0x007B0DA0, 0x007BCE40)),
        ("-2.0", (0x0079DF26, 0x007B0D8C, 0x007B0E18, 0x007BCEAE)),
    ):
        for address in addresses:
            result.append((address, text.encode("utf-16le").hex(),
                           text.replace(".0", ".3").encode("utf-16le").hex()))
    return tuple(result)


def direct_incoming_branches(image: bytes) -> list[dict]:
    """Conservative aligned-word scan; absence does not exclude indirect entry."""
    result = []
    for offset in range(0, len(image) - 3, 4):
        word = struct.unpack_from("<I", image, offset)[0]
        if word & 0x0E000000 != 0x0A000000:
            continue
        address = MAIN_BASE + offset
        displacement = word & 0xFFFFFF
        if displacement & 0x800000:
            displacement -= 0x1000000
        target = (address + 8 + displacement * 4) & 0xFFFFFFFF
        if SETTER_START <= target < SETTER_END and not SETTER_START <= address < SETTER_END:
            result.append({"source": hex(address), "target": hex(target)})
    return result


def exhaustive_setters(image: bytes, candidate: bytes) -> dict:
    """Execute both setters for all possible signed-16 PTP property inputs."""
    expected = ({2000 if v == 2333 else -2000 if v == -2333 else v:
                 20 if c == 23 else -20 if c == -23 else c
                 for v, c in zip(VALUES, CODES)}, dict(zip(VALUES, CODES)))
    saved_registers = (UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                       UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                       UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP)
    reports = []
    for name, data, lookup in zip(("stock", "symmetric23"), (image, candidate), expected):
        uc = arm(data)
        saved = {reg: uc.reg_read(reg) for reg in saved_registers}
        uc.reg_write(UC_ARM_REG_LR, 0x20005000)
        accepted = []
        for value in range(-32768, 32768):
            uc.mem_write(STATE_BYTE, b"\x5a")
            uc.reg_write(UC_ARM_REG_R2, value & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_R4, 0)
            uc.emu_start(SETTER_START, 0x0010BEE0, count=1000)
            if uc.reg_read(UC_ARM_REG_PC) != 0x0010BEE0:
                raise AssertionError((name, value, "unexpected exit"))
            raw = uc.mem_read(STATE_BYTE, 1)[0]
            result = (uc.reg_read(UC_ARM_REG_R4) & 0xFFFFFFFF, raw)
            target = (0, lookup[value] & 0xFF) if value in lookup else (0xFFFFFFFF, 0x5A)
            if result != target:
                raise AssertionError((name, value, result, target))
            if value in lookup:
                accepted.append(value)
        assert all(uc.reg_read(reg) == previous for reg, previous in saved.items())
        if name == "symmetric23":
            assert uc.reg_read(UC_ARM_REG_LR) == 0x20005000
        reports.append({"image": name, "signed16_inputs_executed": 65536,
                        "accepted_values": accepted, "invalid_inputs_rejected": 65536 - len(accepted),
                        "r5_through_r12_and_stack_preserved": True})
    return {"both_setters_executed_for_all_signed16_inputs": True, "results": reports}


def probe(image: bytes) -> tuple[bytes, dict]:
    candidate = patch(image, entries(image))
    matrix = []
    for index, (value, code) in enumerate(zip(VALUES, CODES)):
        written = setter(candidate, value)
        assert written == {"status": 0, "state_code": code}, (value, written)
        assert menu_index_to_code(candidate, index) == code
        assert display_index(candidate, code) == index
        read = getter(candidate, code)
        if value == 0:
            assert read == getter(image, 0)
        else:
            assert read == {"branch": "value", "ptp_value": value}, (code, read)
        if code != 0:
            assert label_route(candidate, code) == label_route(image, STOCK_CODES[index])
        assert menu_label_route(candidate, index) == menu_label_route(image, index)
        matrix.append({"ptp_input": value, "compact_code": code, "menu_index": index,
                       "getter_value_written": read["ptp_value"], "getter_route": read["branch"]})
    invalid = (-32768, -2334, -2332, -2000, -1999, -1, 1, 500, 1999, 2000, 2332, 2334, 32767)
    for value in invalid:
        assert setter(candidate, value) == {"status": -1, "state_code": None}, value
    for code in CODES:
        assert image_addition(candidate, code) == 100 + code
        assert capture_param_copies(candidate, 100 + code) == [100 + code] * 2
    assert direct_incoming_branches(image) == []
    changed = [i for i, (a, b) in enumerate(zip(image, candidate)) if a != b]
    return candidate, {
        "scope": "local instruction emulation only; no camera or media access",
        "variant": "exposure-symmetric23-lab",
        "official_main_sha256": MAIN_SHA256,
        "candidate_main_sha256": hashlib.sha256(candidate).hexdigest(),
        "changed_main_payload_bytes": len(changed),
        "setter_replaced_block": [hex(SETTER_START), hex(SETTER_END)],
        "setter_generated_code_and_literals_bytes": 76,
        "direct_external_branches_into_replaced_block": [],
        "indirect_entries_excluded": False,
        "canonical_roundtrips": matrix,
        "invalid_ptp_inputs_rejected": list(invalid),
        "menu_and_live_overlay_label_routes_match_stock_positions": True,
        "positive_labels": "+2.3",
        "negative_labels": "-2.3",
        "image_state_for_base_100": [100 + code for code in CODES],
        "two_parameter_builder_local_copies_preserved": True,
        "retained_legacy_compact_codes_20_not_migrated": True,
        "physical_exposure_measured": False,
        "installed_on_camera": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--exhaustive", action="store_true", help="Execute both setters for all signed-16 inputs")
    parser.add_argument("--journal", type=Path, help="Write source-only journal; output BIN hash is pinned separately")
    args = parser.parse_args()
    image = args.main.read_bytes()
    candidate, result = probe(image)
    if args.exhaustive:
        result["exhaustive_setter_comparison"] = exhaustive_setters(image, candidate)
    if args.journal:
        journal = {"target": "COOLPIX B700 official V1.6 firmware.bin",
                   "purpose": "UNFLASHED coherent +/-2333 PTP and +/-23 menu/overlay endpoints; replaces +/-2000 inputs",
                   "expected_output_sha256": OUTPUT_SHA256,
                   "patches": [{"offset": hex(address - MAIN_BASE), "expected": before, "replacement": after}
                               for address, before, after in entries(image)]}
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
