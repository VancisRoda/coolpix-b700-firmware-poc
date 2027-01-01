"""Emulate two unflashed three-shot AEB-spacing replacements for B700 V1.6.

The third +/-1.0 menu choice becomes +/-1.3 or +/-2.0. This changes an actual
signed three-frame offset table and its shared label, not only the menu text.
Only local complete ARM setting/apply calls are executed. No camera is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R4, UC_ARM_REG_SP)

from exposure_display_probe import patch
from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK, WORK_BASE, arm, signed_byte


STATE = 0xC1C005FC
ENABLED = 0xC1C10058
FRAME = 0xC1C10057
OUTPUT = 0xC1CECC5C
TABLE = 0x00746762
LABEL = 0x007A129C
RETURN = WORK_BASE + 0x4000
COMPACT_CODES = (-23, -20, -17, -13, -10, -7, -3, 0, 3, 7, 10, 13, 17, 20, 23)
VARIANTS = {
    "aeb-13-lab": {"code": 13, "label": "±1.3",
                   "output_sha256": "8145b4327431bac8aadf0eb4dffc4f4d4156f534ef9877281eb04547018917e3"},
    "aeb-20-lab": {"code": 20, "label": "±2.0",
                   "output_sha256": "265865a38d55376bef17322732a8dec39edfd26775607ee737228cd0b84a7dec"},
}


def entries(variant: str) -> tuple:
    config = VARIANTS[variant]
    code = config["code"]
    return (
        (TABLE, "00f60a", bytes((0, -code & 0xFF, code)).hex()),
        (LABEL, "±1.0".encode("utf-16le").hex(), config["label"].encode("utf-16le").hex()),
    )


class AebMachine:
    """Reuse immutable image mapping while reseeding the complete call state."""

    def __init__(self, image: bytes):
        self.uc = arm(image)
        self.writes = []

        def record(_uc, _access, address, size, value, _user):
            self.writes.append((address, size, value))

        self.uc.hook_add(UC_HOOK_MEM_WRITE, record)

    def apply(self, selection: int, frame: int, compensation: int = 0) -> dict:
        uc = self.uc
        # Retain a known valid prior AEB setting to test the disable command.
        uc.mem_write(STATE + 0xBC, b"\x03\x03")
        uc.mem_write(STATE + 0x9B, bytes([compensation & 0xFF]))
        uc.mem_write(ENABLED, b"\x01")
        uc.mem_write(FRAME, bytes([frame & 0xFF]))
        uc.mem_write(OUTPUT, b"\x5a")
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RETURN)
        uc.reg_write(UC_ARM_REG_R4, 0xA0A00000)
        uc.reg_write(UC_ARM_REG_R0, selection)
        self.writes.clear()
        uc.emu_start(0x001404EC, RETURN, count=2000)
        assert uc.reg_read(UC_ARM_REG_PC) == RETURN
        assert uc.reg_read(UC_ARM_REG_SP) == STACK
        assert uc.reg_read(UC_ARM_REG_R4) == 0xA0A00000
        allowed = {ENABLED, STATE + 0xBC, STATE + 0xBD, OUTPUT}
        extra = [a for a, _, _ in self.writes if not STACK - 32 <= a < STACK and a not in allowed]
        assert not extra, [hex(a) for a in extra]
        return {"applied_compact_code": signed_byte(uc.mem_read(OUTPUT, 1)[0]),
                "enabled": uc.mem_read(ENABLED, 1)[0],
                "shot_count_state": uc.mem_read(STATE + 0xBC, 1)[0],
                "spacing_index": uc.mem_read(STATE + 0xBD, 1)[0]}


def label_xrefs(image: bytes) -> list[str]:
    result = []
    target = struct.pack("<I", LABEL)
    start = 0
    while True:
        offset = image.find(target, start)
        if offset < 0:
            return result
        result.append(hex(MAIN_BASE + offset))
        start = offset + 1


def probe(image: bytes, variant: str) -> tuple[bytes, dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    candidate = patch(image, entries(variant))
    stock, modified = AebMachine(image), AebMachine(candidate)
    code = VARIANTS[variant]["code"]
    expected_stock = {0: (0, 0, 0), 1: (0, -3, 3), 2: (0, -7, 7), 3: (0, -10, 10)}
    expected_new = dict(expected_stock)
    expected_new[3] = (0, -code, code)
    rows = []
    for selection in range(4):
        old_frames, new_frames = [], []
        for frame in range(3):
            old = stock.apply(selection, frame)
            new = modified.apply(selection, frame)
            assert old["applied_compact_code"] == expected_stock[selection][frame]
            assert new["applied_compact_code"] == expected_new[selection][frame]
            assert old["enabled"] == new["enabled"] == (0 if selection == 0 else 1)
            old_frames.append(old["applied_compact_code"])
            new_frames.append(new["applied_compact_code"])
        rows.append({"menu_setting_index": selection, "stock_three_frame_codes": old_frames,
                     "candidate_three_frame_codes": new_frames})
    # The original three-frame table guard uses an unsigned byte counter.
    for frame in range(256):
        for machine, expected in ((stock, expected_stock[3]), (modified, expected_new[3])):
            result = machine.apply(3, frame)
            assert result["applied_compact_code"] == (expected[frame] if frame < 3 else 0)
    observed = []
    for base in COMPACT_CODES:
        for selection in range(4):
            for frame in range(3):
                expected = base + expected_new[selection][frame]
                result = modified.apply(selection, frame, base)
                assert -128 <= expected <= 127
                assert result["applied_compact_code"] == expected, (base, selection, frame, result, expected)
                observed.append(expected)
    xrefs = label_xrefs(image)
    assert xrefs == ["0x757ff4", "0x758710"]
    assert candidate[LABEL - MAIN_BASE:LABEL - MAIN_BASE + 8].decode("utf-16le") == VARIANTS[variant]["label"]
    return candidate, {
        "variant": variant,
        "scope": "complete local ARM AEB setter/apply path, not captured images",
        "external_call_stubs_used": False,
        "official_main_sha256": MAIN_SHA256,
        "candidate_main_sha256": hashlib.sha256(candidate).hexdigest(),
        "changed_main_payload_bytes": sum(a != b for a, b in zip(image, candidate)),
        "third_menu_label_stock": "±1.0",
        "third_menu_label_candidate": VARIANTS[variant]["label"],
        "shared_label_pointer_locations": xrefs,
        "sequence_table_address": hex(TABLE),
        "setting_and_apply_entry": "0x1404ec",
        "aeb_getter_entry": "0x140448",
        "aeb_frame_offset_entry": "0x140494",
        "three_frame_setting_comparison": rows,
        "all_256_byte_frame_indices_checked": True,
        "frame_indices_above_2_use_zero_offset": True,
        "normal_and_symmetric23_compact_codes_checked": list(COMPACT_CODES),
        "combined_applied_code_range": [min(observed), max(observed)],
        "combined_arithmetic_has_no_signed_byte_wrap": True,
        "only_expected_state_output_and_stack_writes": True,
        "installed_on_camera": False,
        "active_camera_ui_verified": False,
        "physical_exposure_verified": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--variant", choices=VARIANTS, default="aeb-20-lab")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    image = args.main.read_bytes()
    _candidate, result = probe(image, args.variant)
    if args.journal:
        journal = {"target": "COOLPIX B700 official V1.6 firmware.bin",
                   "purpose": "UNFLASHED third three-shot AEB spacing replacement " + VARIANTS[args.variant]["label"],
                   "expected_output_sha256": VARIANTS[args.variant]["output_sha256"],
                   "patches": [{"offset": hex(a - MAIN_BASE), "expected": b, "replacement": c}
                               for a, b, c in entries(args.variant)]}
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
