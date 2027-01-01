"""Read and execute the actual Nikon RAM exposure-compensation widget lookup.

The thirteen-row native widget uses ASCII numeric text in expanded .data.
This is separate from the UTF-16 flash-compensation language resources and
the older raw-main overlay experiment. It can execute the actual native
formatter after row selection; drawing and the physical screen are untested.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R2,
                               UC_ARM_REG_R4, UC_ARM_REG_R7)

from exposure_display_probe import patch
from exposure_core23_lab import entries as core_entries
from ptp_emulate import MAIN_BASE, MAIN_SHA256, STACK, STATE_BYTE, WORK_BASE, arm
from runtime_sections import SECTIONS, extract_sections


DATA_BASE = 0xC0CEB800
DATA_SHA256 = SECTIONS["data"]["expanded_sha256"]
WIDGET = 0xC0D6BE68
INDEX_BYTE = 0xC1C00695
TEXTS = ("-2.0", "-1.7", "-1.3", "-1.0", "-0.7", "-0.3", " 0.0",
         "+0.3", "+0.7", "+1.0", "+1.3", "+1.7", "+2.0")
RAM_PATCHES = (
    (0xC0D6BE72, b"-2.0", b"-2.3"),
    (0xC0D6BF62, b"+2.0", b"+2.3"),
)


def map_data(image: bytes, data: bytes):
    uc = arm(image)
    start = DATA_BASE & ~0xFFF
    end = (DATA_BASE + len(data) + 0xFFF) & ~0xFFF
    uc.mem_map(start, end - start)
    uc.mem_write(DATA_BASE, data)
    return uc


def widget_route(image: bytes, data: bytes, index: int, *, format_text: bool = False) -> dict:
    uc = map_data(image, data)
    uc.mem_write(INDEX_BYTE, bytes([index & 0xFF]))
    stopped = []
    selected = {}

    def stop(emulator, address, _size, _user):
        if address == 0x00230F74:
            pointer = emulator.reg_read(UC_ARM_REG_R2)
            selected.update({"path": "selected_before_formatter", "index": index,
                             "text_pointer": hex(pointer),
                             "text": bytes(emulator.mem_read(pointer, 10)).split(b"\0", 1)[0].decode("ascii"),
                             "two_glyph_fields": [emulator.reg_read(UC_ARM_REG_R4), emulator.reg_read(UC_ARM_REG_R7)]})
            if format_text:
                return
        if address == 0x00230F84 or address == 0x00230F74 or (format_text and address == 0x00230F78):
            stopped.append(address)
            emulator.emu_stop()

    uc.hook_add(UC_HOOK_CODE, stop)
    uc.emu_start(0x00230F2C, 0x00230F88, count=10000)
    assert len(stopped) == 1
    if stopped[0] == 0x00230F84:
        return {"path": "no_matching_row"}
    if format_text:
        formatted = bytes(uc.mem_read(STACK, 10)).split(b"\0", 1)[0].decode("ascii")
        assert formatted == selected["text"]
        selected["formatted_text"] = formatted
        selected["native_formatter_executed"] = True
    return selected


def index_handoff(image: bytes, code: int) -> int:
    """Execute the native ordinary-index getter followed by its actual UI store."""
    uc = arm(image)
    uc.mem_write(STATE_BYTE, bytes([code & 0xFF]))
    uc.mem_write(INDEX_BYTE, b"\xff")
    uc.reg_write(UC_ARM_REG_R4, 0xC1C005FC)
    uc.emu_start(0x001DBB5C, 0x001DBB64, count=1000)
    assert uc.reg_read(UC_ARM_REG_PC) == 0x001DBB64
    return uc.mem_read(INDEX_BYTE, 1)[0]


def runtime_journal() -> dict:
    return {"target": "COOLPIX B700 official V1.6 expanded .data",
            "domain": "runtime.data", "linked_base": hex(DATA_BASE),
            "input_sha256": DATA_SHA256,
            "purpose": "UNFLASHED actual ordinary compensation widget ASCII endpoint labels; pair with isolated control-core",
            "patches": [{"offset": hex(address - DATA_BASE), "expected": before.hex(), "replacement": after.hex()}
                        for address, before, after in RAM_PATCHES]}


def probe(image: bytes) -> dict:
    if hashlib.sha256(image).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    sections, _metadata = extract_sections(image)
    data = sections["data"]
    assert hashlib.sha256(data).hexdigest() == DATA_SHA256
    assert struct.unpack_from("<I", image, 0x002311B8 - MAIN_BASE)[0] == WIDGET
    changed = bytearray(data)
    for address, before, after in RAM_PATCHES:
        off = address - DATA_BASE
        assert changed[off:off + len(before)] == before
        changed[off:off + len(after)] = after
    core = patch(image, core_entries(image))
    rows = []
    for row, text in enumerate(TEXTS):
        index = 12 - row
        original = widget_route(image, data, index, format_text=True)
        candidate = widget_route(core, bytes(changed), index, format_text=True)
        expected = text.replace("2.0", "2.3") if index in (0, 12) else text
        assert original["text"] == text and candidate["text"] == expected
        assert original["two_glyph_fields"] == candidate["two_glyph_fields"]
        rows.append({"index": index, "stock_text": text, "candidate_text": expected,
                     "text_pointer": original["text_pointer"]})
    assert widget_route(image, data, 255)["path"] == "no_matching_row"
    assert index_handoff(image, 20) == index_handoff(core, 23) == 0
    assert index_handoff(image, -20) == index_handoff(core, -23) == 12
    return {
        "scope": "native ordinary exposure widget row selection and actual ASCII formatting; drawing untested",
        "official_main_sha256": MAIN_SHA256, "runtime_data_sha256": DATA_SHA256,
        "widget_table": hex(WIDGET), "row_bytes": 20, "row_count": 13,
        "native_table_literal": "0x2311b8", "native_row_loop": "0x230f30",
        "native_loop_bound_helper": "0x4421d0: cmp r4,#13",
        "ordinary_index_byte": hex(INDEX_BYTE),
        "ordinary_index_getter_to_ui_store": "0x1dbb5c ->0x174960 ->0x1dbb60",
        "selected_text_pointer_ready_at": "0x230f74",
        "rows": rows,
        "other_eleven_text_rows_and_glyph_fields_preserved": True,
        "new_endpoints_select_expected_actual_widget_rows": True,
        "actual_text_formatting_executed": True,
        "actual_drawing_executed": False,
        "invalid_index255_has_no_matching_row": True,
        "utf16_flash_compensation_language_resources_unchanged": True,
        "physical_camera_ui_verified": False,
        "changed_expanded_data_bytes": sum(a != b for a, b in zip(data, changed)),
        "installed_on_camera": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    result = probe(args.main.read_bytes())
    if args.journal:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        args.journal.write_text(json.dumps(runtime_journal(), indent=2) + "\n", encoding="utf-8")
    output = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
