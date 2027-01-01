"""Check the real Nikon AEB third-choice resource in all37 language tables.

Each native resource0xc6 is +/-1.0 or +/-1,0. The paired runtime journal
changes it to1.3/1,3 or2.0/2,0 while preserving each locale's separator.
The complete native string getter is executed; no camera drawing is claimed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

from exposure_ui_ram_lab import DATA_BASE, DATA_SHA256, map_data
from ptp_emulate import MAIN_SHA256, WORK_BASE
from runtime_sections import extract_sections


LANGUAGES = 0xC0D6D838
LANGUAGE_BYTE = 0xC1D4BE48
RESOURCE_ID = 0xC6
VARIANTS = ("aeb-13-lab", "aeb-20-lab")


def text_at(data: bytes, address: int) -> str:
    off = address - DATA_BASE
    if not 0 <= off <= len(data) - 10:
        raise ValueError("AEB resource pointer outside expanded data")
    return data[off:off + 10].decode("utf-16le").split("\0", 1)[0]


def entries(data: bytes, variant: str) -> tuple:
    if variant not in VARIANTS:
        raise ValueError("Unsupported AEB runtime-label variant")
    if hashlib.sha256(data).hexdigest() != DATA_SHA256:
        raise ValueError("Expected exact official expanded .data")
    changes = {}
    for language in range(37):
        table = struct.unpack_from("<I", data, LANGUAGES - DATA_BASE + 4 * language)[0]
        pointer = struct.unpack_from("<I", data, table - DATA_BASE + 4 * RESOURCE_ID)[0]
        old = text_at(data, pointer)
        if old not in ("±1.0", "±1,0"):
            raise ValueError((language, hex(pointer), old))
        new = old[:-1] + "3" if variant == "aeb-13-lab" else old.replace("1", "2", 1)
        changes[pointer] = (old.encode("utf-16le"), new.encode("utf-16le"))
    return tuple((address, before, after) for address, (before, after) in sorted(changes.items()))


def native_resource(uc, language: int) -> tuple[int, str]:
    uc.mem_write(LANGUAGE_BYTE, bytes([language]))
    uc.reg_write(UC_ARM_REG_R0, RESOURCE_ID)
    uc.reg_write(UC_ARM_REG_LR, WORK_BASE + 0x4000)
    uc.emu_start(0x00678674, WORK_BASE + 0x4000, count=1000)
    assert uc.reg_read(UC_ARM_REG_PC) == WORK_BASE + 0x4000
    pointer = uc.reg_read(UC_ARM_REG_R0)
    return pointer, bytes(uc.mem_read(pointer, 10)).decode("utf-16le").split("\0", 1)[0]


def probe(image: bytes, variant: str) -> tuple[dict, dict]:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    data = extract_sections(image)[0]["data"]
    changes = entries(data, variant)
    candidate = bytearray(data)
    for address, before, after in changes:
        candidate[address - DATA_BASE:address - DATA_BASE + len(before)] = after
    original_uc = map_data(image, data)
    modified_uc = map_data(image, bytes(candidate))
    rows = []
    for language in range(37):
        pointer, old = native_resource(original_uc, language)
        new_pointer, new = native_resource(modified_uc, language)
        expected = old[:-1] + "3" if variant == "aeb-13-lab" else old.replace("1", "2", 1)
        assert new_pointer == pointer and new == expected
        rows.append({"language_index": language, "resource_pointer": hex(pointer),
                     "stock": old, "candidate": new})
    journal = {"target": "COOLPIX B700 official V1.6 expanded .data",
               "domain": "runtime.data", "linked_base": hex(DATA_BASE),
               "input_sha256": DATA_SHA256,
               "purpose": "UNFLASHED native AEB third-choice labels for all37 language slots; pair with " + variant,
               "patches": [{"offset": hex(address - DATA_BASE), "expected": before.hex(), "replacement": after.hex()}
                           for address, before, after in changes]}
    return journal, {
        "variant": variant + "-runtime-ui",
        "scope": "complete native Nikon string getter for AEB resource0xc6",
        "runtime_data_sha256": DATA_SHA256,
        "native_getter": "0x678674", "language_getter": "0x6786b4",
        "language_pointer_array": hex(LANGUAGES), "resource_id": hex(RESOURCE_ID),
        "language_slots_tested": 37,
        "unique_resource_strings_patched": len(changes),
        "locale_decimal_separator_preserved": True,
        "changed_expanded_data_bytes": sum(a != b for a, b in zip(data, candidate)),
        "external_call_stubs_used": False,
        "results": rows,
        "physical_camera_ui_verified": False,
        "installed_on_camera": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--variant", choices=VARIANTS, default="aeb-20-lab")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    journal, result = probe(args.main.read_bytes(), args.variant)
    if args.journal:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
