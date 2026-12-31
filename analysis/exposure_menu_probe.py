"""Emulate an unflashed +23 exposure-menu lead in official B700 V1.6 ARM code.

Reads only the caller's locally decoded official main.payload. Changes seven
spans in emulator memory; does not write a firmware file or access a camera.

Run: python analysis/exposure_menu_probe.py --main build/main.payload
Requires: pip install unicorn
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_R5

from ptp_emulate import MAIN_BASE, MAIN_SHA256, display_index, menu_index_to_code


PATCHES = (
    # First entry of the index-to-code table: +20 -> +23.
    (0x00748B32, "14", "17"),
    # Inverse conversion: accept +23 at index 0.
    (0x001749A4, "030050e2", "060050e3"),  # subs r0,r0,#3 -> cmp r0,#6
    # Preserve the original indices for every negative code.
    (0x001749B0, "280090e2", "250090e2"),  # adds r0,r0,#40 -> #37
    # Four same-length UTF-16LE labels. The active P-mode copy is unverified.
    (0x0079DEB8, "+2.0".encode("utf-16le").hex(), "+2.3".encode("utf-16le").hex()),
    (0x007B0D1E, "+2.0".encode("utf-16le").hex(), "+2.3".encode("utf-16le").hex()),
    (0x007B0DA0, "+2.0".encode("utf-16le").hex(), "+2.3".encode("utf-16le").hex()),
    (0x007BCE40, "+2.0".encode("utf-16le").hex(), "+2.3".encode("utf-16le").hex()),
)
EXPECTED_CODES = (23, 17, 13, 10, 7, 3, 0, -3, -7, -10, -13, -17, -20)
STATE_PTR_LITERAL = 0x001405D0
OUTPUT_PTR_LITERAL = 0x001405EC
CAPTURE_BUILDER_SLICES = ((0x00155454, 0x00155468), (0x00193004, 0x00193018))
CAPTURE_BLOCK = 0x20000000
CAPTURE_FORWARDERS = (
    (0x0043A4FC, 0x0043A50C, 0xCC),
    (0x0043BF94, 0x0043BF9C, 0xD1),
)
CAPTURE_GLOBAL = 0xC1C97C74


def u32(image: bytes, address: int) -> int:
    offset = address - MAIN_BASE
    return int.from_bytes(image[offset:offset + 4], "little")


def image_addition(image: bytes, code: int, base: int = 100) -> int:
    """Run the immediate image-state addition, not the full capture pipeline."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
    uc.mem_write(MAIN_BASE, bytes(image))
    uc.mem_map(0xC1C00000, 0x200000)
    state = u32(image, STATE_PTR_LITERAL)
    output = u32(image, OUTPUT_PTR_LITERAL)
    uc.mem_write(state + 0x9B, bytes([code & 0xFF]))
    uc.reg_write(UC_ARM_REG_R4, state)
    uc.reg_write(UC_ARM_REG_R0, base)
    stopped = []

    def stop_after_store(emulator: Uc, address: int, _size: int, _data: object) -> None:
        if address == 0x000EE0D8:
            stopped.append(address)
            emulator.emu_stop()

    uc.hook_add(UC_HOOK_CODE, stop_after_store)
    uc.emu_start(0x00140580, 0x00140590, count=100)
    if stopped != [0x000EE0D8]:
        raise RuntimeError("Image-state addition did not reach its expected store")
    return uc.mem_read(output, 1)[0]


def capture_param_copies(image: bytes, state_byte: int) -> list[int]:
    """Follow two local parameter-builder copies, not the sensor pipeline."""
    results = []
    for start, end in CAPTURE_BUILDER_SLICES:
        uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
        uc.mem_write(MAIN_BASE, bytes(image))
        uc.mem_map(0xC1C00000, 0x200000)
        uc.mem_map(CAPTURE_BLOCK, 0x1000)
        uc.mem_write(0xC1CECC5C, bytes([state_byte & 0xFF]))
        uc.reg_write(UC_ARM_REG_R4, CAPTURE_BLOCK)
        uc.reg_write(UC_ARM_REG_R0, 0)
        uc.reg_write(UC_ARM_REG_R1, 0)
        uc.emu_start(start, end, count=10)
        if uc.reg_read(UC_ARM_REG_PC) != end:
            raise RuntimeError(f"Parameter builder at {start:#x} did not reach {end:#x}")
        results.append(uc.mem_read(CAPTURE_BLOCK + 0x71, 1)[0])
    return results


def capture_param_forwarders(image: bytes, field_byte: int) -> list[int]:
    """Test independent struct copies; their link to the builders is unproved."""
    results = []
    for start, end, dest_offset in CAPTURE_FORWARDERS:
        uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        uc.mem_map(MAIN_BASE, (len(image) + 0xFFF) & ~0xFFF)
        uc.mem_write(MAIN_BASE, bytes(image))
        uc.mem_map(0xC1C00000, 0x200000)
        uc.mem_map(CAPTURE_BLOCK, 0x1000)
        uc.mem_write(CAPTURE_BLOCK + 0x71, bytes([field_byte & 0xFF]))
        uc.reg_write(UC_ARM_REG_R4, CAPTURE_BLOCK)
        uc.reg_write(UC_ARM_REG_R5, CAPTURE_GLOBAL)
        uc.emu_start(start, end, count=10)
        if uc.reg_read(UC_ARM_REG_PC) != end:
            raise RuntimeError(f"Forwarder at {start:#x} did not reach {end:#x}")
        results.append(uc.mem_read(CAPTURE_GLOBAL + dest_offset, 1)[0])
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    args = parser.parse_args()
    original = args.main.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    if digest != MAIN_SHA256:
        parser.error(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}; got {digest}")

    patched = bytearray(original)
    for address, before_hex, after_hex in PATCHES:
        offset = address - MAIN_BASE
        before, after = bytes.fromhex(before_hex), bytes.fromhex(after_hex)
        if patched[offset:offset + len(before)] != before:
            raise RuntimeError(f"Unexpected official bytes at {address:#x}")
        patched[offset:offset + len(before)] = after

    codes = tuple(menu_index_to_code(patched, i) for i in range(13))
    indices = tuple(display_index(patched, code) for code in codes)
    if codes != EXPECTED_CODES or indices != tuple(range(13)):
        raise AssertionError(f"Menu mapping is inconsistent: {codes}, {indices}")
    stock_codes = tuple(menu_index_to_code(original, i) for i in range(13))
    if codes[1:] != stock_codes[1:]:
        raise AssertionError("An unrelated menu option changed")
    result = {
        "scope": "in-memory ARM emulation only; no firmware file or physical test",
        "patched_addresses": [f"0x{address:08x}" for address, _, _ in PATCHES],
        "label_replacement": "+2.0 -> +2.3 (four same-length copies; active copy unverified)",
        "index_to_code": list(codes),
        "code_to_index": list(indices),
        "stock_image_state_for_base_100_code_20": image_addition(original, 20),
        "proposed_image_state_for_base_100_code_23": image_addition(original, 23),
        "parameter_builder_copies_for_proposed_state": capture_param_copies(
            original, image_addition(original, 23)
        ),
        "independent_struct_forwarders_for_field_123": capture_param_forwarders(original, 123),
        "physical_exposure_verified": False,
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
