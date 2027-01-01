"""Resolve the Fn row's middle word as native bitmap content, not an action.

This offline probe executes the native kind-1 render handoff and bitmap
getter. A fixed synthetic widget/vtable replaces only the eventual draw
target, which is not called. Original bitmap pixels are decoded for bounds
and hashes but are not included in this source or its JSON report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP,
                               UC_ARM_REG_R10)

from menu_runtime_ui_lab import (DATA_BASE, FN_BITMAP_IDS, FN_ROWS,
                                  fn_assignments, resource_text, ui_arm)
from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK, WORK_BASE
from runtime_sections import extract_sections


BITMAP_POINTER_TABLE = 0x007FF644
NATIVE_GENERIC_FN_ICON = 0x1AC
WIDGET = WORK_BASE + 0x1000
VTABLE = WORK_BASE + 0x1800
METADATA = WORK_BASE + 0x2000
CONTENT = WORK_BASE + 0x2100
RETURN = WORK_BASE + 0x4000


def bitmap_metadata(main: bytes, resource_id: int) -> dict:
    if resource_id not in FN_BITMAP_IDS + (NATIVE_GENERIC_FN_ICON,):
        raise ValueError("Resource is outside this narrow audited set")
    handle = BITMAP_POINTER_TABLE + resource_id * 4
    pointer, = struct.unpack_from("<I", main, handle - MAIN_BASE)
    a, b, flags, packed_size, source = struct.unpack_from("<5I", main, pointer - MAIN_BASE)
    width, height = a >> 16, b & 0xFFFF
    if (width, height, b >> 16, flags) != (72, 36, 8, 1):
        raise ValueError("Unexpected bitmap dimensions, depth or descriptor flags")
    offset = source - MAIN_BASE
    if not 0 < packed_size <= 8192 or not 0 <= offset <= len(main) - packed_size:
        raise ValueError("Bitmap compressed data exceeds the provided image")
    packed = main[offset:offset + packed_size]
    if packed_size < 2 * height:
        raise ValueError("Missing bitmap row-offset table")
    pixels = bytearray()
    for row in range(height):
        cursor, = struct.unpack_from("<H", packed, row * 2)
        if cursor < 2 * height or cursor >= len(packed):
            raise ValueError("Bitmap row offset is out of bounds")
        output = bytearray()
        while True:
            if cursor >= len(packed):
                raise ValueError("Unterminated bitmap row")
            token = packed[cursor]
            cursor += 1
            if token == 0:
                break
            length = token & 0x7F
            if not length or len(output) + length > width:
                raise ValueError("Bitmap run exceeds its row")
            if token & 0x80:
                if cursor >= len(packed):
                    raise ValueError("Truncated repeated pixel")
                output.extend([packed[cursor]] * length)
                cursor += 1
            else:
                if cursor + length > len(packed):
                    raise ValueError("Truncated literal pixels")
                output.extend(packed[cursor:cursor + length])
                cursor += length
        if len(output) != width:
            raise ValueError("Bitmap row has an unexpected pixel count")
        pixels.extend(output)
    return {"bitmap_id": hex(resource_id), "native_handle": hex(handle),
            "descriptor": hex(pointer), "packed_data": hex(source),
            "width": width, "height": height, "pixel_depth": b >> 16,
            "format_word_low_half": a & 0xFFFF, "packed_bytes": packed_size,
            "decoded_pixel_count": len(pixels),
            "palette_indices": sorted(set(pixels)),
            "packed_sha256": hashlib.sha256(packed).hexdigest(),
            "decoded_pixel_sha256": hashlib.sha256(pixels).hexdigest()}


def native_render_handoff(main: bytes, data: bytes, resource_id: int) -> dict:
    uc = ui_arm(main, data)
    uc.mem_write(WIDGET, struct.pack("<I", VTABLE))
    uc.mem_write(VTABLE + 0x264, struct.pack("<I", RETURN))
    uc.mem_write(METADATA, struct.pack("<5I", 0, 0, 1, 1, 0))
    uc.mem_write(CONTENT, struct.pack("<I", resource_id))
    uc.reg_write(UC_ARM_REG_R4, WIDGET)
    uc.reg_write(UC_ARM_REG_R5, METADATA)
    uc.reg_write(UC_ARM_REG_R6, CONTENT)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    # Start at the real kind/visibility dispatch and stop before the virtual
    # draw method. All intervening instructions and leaf helpers are native.
    uc.emu_start(0x0027CF40, 0x0027CF88, count=300)
    if uc.reg_read(UC_ARM_REG_PC) != 0x0027CF88:
        raise RuntimeError("Native kind-1 rendering handoff did not reach its draw call")
    expected = (WIDGET, 0, BITMAP_POINTER_TABLE + resource_id * 4, RETURN)
    actual = tuple(uc.reg_read(register) for register in
                   (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R10))
    if actual != expected:
        raise AssertionError((actual, expected))
    return {"bitmap_id": hex(resource_id), "kind": 1,
            "native_render_path": ["0x0027cf40", "0x0027cf74", "0x00678610",
                                   "0x0027a74c", "0x00677c10", "0x0027cf88"],
            "virtual_bitmap_handle_argument_r2": hex(actual[2]),
            "draw_method_executed": False,
            "draw_method_target_is_explicit_synthetic_input": True}


def native_aeb_definition(main: bytes, data: bytes) -> dict:
    uc = ui_arm(main, data)
    uc.reg_write(UC_ARM_REG_R0, 0)  # No modify-event operation requested.
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x001DEF5C, RETURN, count=10000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native AEB callback did not return")
    pointer = uc.reg_read(UC_ARM_REG_R0)
    words = struct.unpack("<10I", uc.mem_read(pointer, 40))
    if pointer != 0x0075CEF8 or words[8] >> 16 != 0x115:
        raise AssertionError("Unexpected AEB definition lookup")
    text = resource_text(main, data, words[9])
    return {"callback": "0x001def5c", "lookup": "0x001efdb0",
            "definition_id": "0x115", "definition_pointer": hex(pointer),
            "row_callback": hex(words[2]), "children_pointer": hex(words[6]),
            "packed_child_count": hex(words[7]),
            "title_resource": text,
            "definition_is_a_fn_action_key": False}


def probe(main: bytes) -> dict:
    if hashlib.sha256(main).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    sections, _report = extract_sections(main)
    data = sections["data"]
    rows = fn_assignments(main, data)
    result = []
    for row in rows:
        resource_id = int(row["bitmap_resource_id"], 0)
        result.append({"assignment_index": row["index"],
                       "text": row["english_text"],
                       "middle_word_role": "bitmap resource ID",
                       "bitmap": bitmap_metadata(main, resource_id),
                       "native_handoff": native_render_handoff(main, data, resource_id)})
    generic = {"bitmap": bitmap_metadata(main, NATIVE_GENERIC_FN_ICON),
               "native_handoff": native_render_handoff(main, data, NATIVE_GENERIC_FN_ICON),
               "visual_interpretation": "generic Fn icon, verified by private decoding and visual inspection",
               "requires_new_bitmap_asset": False,
               "is_stock_aeb_assignment": False}
    return {"scope": "authoritative distinction between Fn graphic resource and shortcut dispatch",
            "main_sha256": MAIN_SHA256,
            "runtime_data_sha256": hashlib.sha256(data).hexdigest(),
            "fn_row_table": hex(FN_ROWS), "fn_row_stride": 12,
            "middle_word_role": "bitmap resource ID, not an action or SDK property ID",
            "stock_rows": result, "verified_generic_fn_icon": generic,
            "aeb_definition": native_aeb_definition(main, data),
            "dispatch": {"source": "stored assignment index and frame mapping",
                         "new_frame22_sdk144_application": "verified separately by menu_fn_routing_lab.py",
                         "aeb_specific_fn_action_key_required": False},
            "physical_display_or_button_test": False,
            "original_bitmap_pixels_distributed": False}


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
