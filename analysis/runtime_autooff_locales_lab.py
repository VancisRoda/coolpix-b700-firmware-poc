"""Verify the actual Nikon longest Auto-off label in all37 language slots.

Only native resource0x256 is considered. Each official label must begin with
one unambiguous ASCII30 followed by its existing localized unit text. Only
the leading digit changes to60. This is paired with a separate timer patch;
the script executes the actual native string getter, not the camera UI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

from exposure_ui_ram_lab import DATA_BASE, DATA_SHA256, map_data
from ptp_emulate import MAIN_SHA256, WORK_BASE
from runtime_sections import extract_sections


LANGUAGES = 0xC0D6D838
LANGUAGE_BYTE = 0xC1D4BE48
RESOURCE = 0x256


def text_at(data: bytes, address: int) -> str:
    offset = address - DATA_BASE
    if not 0 <= offset <= len(data) - 2:
        raise ValueError("Resource outside expanded data")
    units = []
    for index in range(128):
        if offset + index * 2 + 2 > len(data):
            raise ValueError("Resource exceeds expanded data")
        value = struct.unpack_from("<H", data, offset + index * 2)[0]
        if value == 0:
            return "".join(chr(unit) for unit in units)
        units.append(value)
    raise ValueError("Unbounded resource")


def resource_rows(data: bytes) -> list[dict]:
    if hashlib.sha256(data).hexdigest() != DATA_SHA256:
        raise ValueError("Expected exact official expanded data")
    rows = []
    for language in range(37):
        table = struct.unpack_from("<I", data, LANGUAGES - DATA_BASE + 4 * language)[0]
        pointer = struct.unpack_from("<I", data, table - DATA_BASE + 4 * RESOURCE)[0]
        label = text_at(data, pointer)
        if not re.fullmatch(r"30\D+", label) or label.count("30") != 1:
            raise ValueError((language, hex(pointer), "Ambiguous original30 label", label))
        rows.append({"language_index": language, "pointer": pointer, "stock_text": label,
                     "candidate_text": "60" + label[2:]})
    return rows


def entries(data: bytes) -> tuple:
    pointers = sorted({row["pointer"] for row in resource_rows(data)})
    return tuple((pointer, "30".encode("utf-16le"), "60".encode("utf-16le")) for pointer in pointers)


def native_resource(uc, language: int) -> tuple[int, str]:
    uc.mem_write(LANGUAGE_BYTE, bytes([language]))
    uc.reg_write(UC_ARM_REG_R0, RESOURCE)
    uc.reg_write(UC_ARM_REG_LR, WORK_BASE + 0x4000)
    uc.emu_start(0x00678674, WORK_BASE + 0x4000, count=1000)
    assert uc.reg_read(UC_ARM_REG_PC) == WORK_BASE + 0x4000
    pointer = uc.reg_read(UC_ARM_REG_R0)
    units = []
    for index in range(128):
        value = int.from_bytes(uc.mem_read(pointer + index * 2, 2), "little")
        if value == 0:
            return pointer, "".join(chr(unit) for unit in units)
        units.append(value)
    raise ValueError("Native getter returned unbounded text")


def probe(image: bytes) -> tuple[dict, dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    data = extract_sections(image)[0]["data"]
    rows = resource_rows(data)
    changes = entries(data)
    candidate = bytearray(data)
    for address, before, after in changes:
        offset = address - DATA_BASE
        assert candidate[offset:offset + len(before)] == before
        candidate[offset:offset + len(after)] = after
    original_uc = map_data(image, data)
    modified_uc = map_data(image, bytes(candidate))
    observed = []
    for row in rows:
        language = row["language_index"]
        original_pointer, original_text = native_resource(original_uc, language)
        new_pointer, new_text = native_resource(modified_uc, language)
        assert original_pointer == new_pointer == row["pointer"]
        assert original_text == row["stock_text"] and new_text == row["candidate_text"]
        assert original_text[2:] == new_text[2:]
        observed.append({**row, "pointer": hex(row["pointer"])})
    journal = {"target": "COOLPIX B700 official V1.6 expanded .data",
               "domain": "runtime.data", "linked_base": hex(DATA_BASE), "input_sha256": DATA_SHA256,
               "purpose": "UNFLASHED native longest Auto-off label30 to60 in all37 language slots; pair with timer-control patch",
               "patches": [{"offset": hex(address - DATA_BASE), "expected": before.hex(), "replacement": after.hex()}
                           for address, before, after in changes]}
    return journal, {
        "scope": "actual native Nikon Auto-off resource0x256 in all37 languages",
        "main_sha256": MAIN_SHA256, "runtime_data_sha256": DATA_SHA256,
        "native_getter": "0x678674", "language_getter": "0x6786b4",
        "language_pointer_array": hex(LANGUAGES), "resource_id": hex(RESOURCE),
        "language_slots_tested": 37, "unique_resource_strings_patched": len(changes),
        "each_original_label_has_one_unambiguous_leading30": True,
        "localized_unit_text_spacing_and_punctuation_preserved": True,
        "changed_expanded_data_bytes": sum(a != b for a, b in zip(data, candidate)),
        "external_call_stubs_used": False, "results": observed,
        "timer_duration_changed_by_this_journal": False,
        "physical_camera_ui_verified": False, "installed_on_camera": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    journal, report = probe(args.main.read_bytes())
    if args.journal:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
