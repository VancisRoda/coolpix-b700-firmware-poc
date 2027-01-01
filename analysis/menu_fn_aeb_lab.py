"""Construct and emulate a tenth native Fn assignment for exposure bracketing.

The native SDK getter/setter, P/S/A mode gate, nine existing assignments and
white-balance subdialogs stay in use. A new frame22 supplies four existing AEB
choices plus the ordinary Fn assignment return item. This module performs no
camera I/O and does not itself write a firmware package.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import *

from menu_fn_routing_lab import CODE_ISLAND, branch, proposed_index_image
from menu_runtime_ui_lab import DATA_BASE, FN_ROWS, resource_text, ui_arm
from ptp_emulate import MAIN_BASE, MAIN_SHA256, WORK_BASE
from runtime_sections import SECTIONS, extract_sections


DATA_END = DATA_BASE + SECTIONS["data"]["expanded_bytes"]
FN_NEW_ROWS = DATA_END
AEB_ROWS = DATA_END + 120
TEXT_HOOK = CODE_ISLAND + 120
AVAILABILITY_ROWS = DATA_END + 180
ORIGINAL_AVAILABILITY_ROWS = 0xC1002500
AVAILABILITY_POINTER = 0x27D794
RETURN = WORK_BASE + 0x4000
OUTPUT = WORK_BASE + 0x5000
CONTENT = 0xC1C885E0


def words(*values: int) -> bytes:
    return struct.pack("<" + "I" * len(values), *values)


def text_render_helper(address: int = TEXT_HOOK) -> bytes:
    """Original ARMv5 code; plain ARM instructions, no Thumb2/MOVW/MOVT.

    The original call clears four words at content+4. Ordinary frames and the
    Off/Fn-return rows tail-call that exact routine. Only frame22 rows1..3 add
    a kind2 short string using the same 20-byte record ABI as native WB text.
    Caller-visible registers and flags match the original clear routine.
    """
    output = bytearray()

    def emit(word: int) -> None:
        output.extend(words(word))

    def jump(destination: int, condition: int = 0xE, link: bool = False) -> None:
        output.extend(branch(address + len(output), destination, condition, link))

    emit(0xE3580016)               # cmp r8,#22
    jump(0x3A9E44, 1)             # bne stock clear
    emit(0xE3570001)               # cmp r7,#1
    jump(0x3A9E44, 3)             # blo stock clear
    emit(0xE3570003)               # cmp r7,#3
    jump(0x3A9E44, 8)             # bhi stock clear
    emit(0xE92D500F)              # push {r0-r3,ip,lr}
    jump(0x3A9E44, link=True)
    emit(0xE10F3000)              # mrs r3,cpsr (save exact stock-clear flags)
    emit(0xE92D000F)              # push {r0-r3}; r3 now holds saved flags
    emit(0xE2400014)              # sub r0,r0,#20 -> content record
    emit(0xE3A01062)              # mov r1,#0x62 (native short-text position)
    emit(0xE5801000)              # str r1,[r0]
    emit(0xE0852105)              # add r2,r5,r5,lsl#2
    emit(0xE0842102)              # add r2,r4,r2,lsl#2
    emit(0xE3A01002)              # mov r1,#2 (native text item)
    emit(0xE5821008)              # str r1,[r2,#8]
    emit(0xE5960008)              # ldr r0,[r6,#8] actual resourceID
    jump(0x678674, link=True)      # native localized UTF16 string getter
    emit(0xE0851105)              # add r1,r5,r5,lsl#2
    emit(0xE08B1101)              # add r1,fp,r1,lsl#2
    emit(0xE2811004)              # add r1,r1,#4
    emit(0xE3A02007)              # mov r2,#7: bounded seven chars + zeroed tail
    loop = address + len(output)
    emit(0xE0D030B2)              # ldrh r3,[r0],#2
    emit(0xE0C130B2)              # strh r3,[r1],#2
    emit(0xE3530000)              # cmp r3,#0
    done_branch = len(output)
    emit(0)                       # beq restore
    emit(0xE2522001)              # subs r2,r2,#1
    jump(loop, 1)                 # bne bounded copy
    restore = address + len(output)
    output[done_branch:done_branch + 4] = branch(address + done_branch, restore, 0)
    emit(0xE8BD000F)              # pop {r0-r3}: stock-clear result, saved flags
    emit(0xE128F003)              # msr cpsr_f,r3
    emit(0xE59D300C)              # ldr r3,[sp,#12] original r3
    emit(0xE59DC010)              # ldr ip,[sp,#16] original ip
    emit(0xE59DE014)              # ldr lr,[sp,#20] original caller return
    emit(0xE28DD018)              # add sp,sp,#24
    emit(0xE12FFF1E)              # bx lr
    return bytes(output)


def availability_helper(address: int) -> bytes:
    """Native gray-state predicate: zero in ordinary P/S/A photo state."""
    output = words(0xE92D4010)  # push {r4,lr}
    output += branch(address + 4, 0x163B74, link=True)
    output += words(0xE3500002)
    output += branch(address + 12, address + 40, condition=1)
    output += words(0xE3A00002)
    output += branch(address + 20, 0x1CBE94, link=True)
    output += words(0xE3500002, 0x1350000A, 0x1350000B,
                    0x03A00000, 0x13A00001, 0xE8BD8010)
    return output


def candidate_sources(stock: bytes, data: bytes) -> tuple[bytes, bytes, dict]:
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        raise ValueError("Expected exact official V1.6 main.payload")
    if len(data) != SECTIONS["data"]["expanded_bytes"]:
        raise ValueError("Expected original expanded runtime.data")
    main = bytearray(proposed_index_image(stock))
    helper = text_render_helper()
    availability_entry = TEXT_HOOK + len(helper)
    helper += availability_helper(availability_entry)
    if any(stock[TEXT_HOOK - MAIN_BASE:TEXT_HOOK - MAIN_BASE + len(helper)]):
        raise ValueError("Expected zero-filled text append space")
    main[TEXT_HOOK - MAIN_BASE:TEXT_HOOK - MAIN_BASE + len(helper)] = helper
    old_clear = branch(0x27C180, 0x3A9E44, link=True)
    if stock[0x27C180 - MAIN_BASE:0x27C184 - MAIN_BASE] != old_clear:
        raise ValueError("Unexpected generic Fn list clear call")
    main[0x27C180 - MAIN_BASE:0x27C184 - MAIN_BASE] = branch(0x27C180, TEXT_HOOK, link=True)
    for address, old, new in ((0xA75AE8, 9, 10), (0xA75B4C, FN_ROWS, FN_NEW_ROWS),
                              (0xA75B40, 0, 5), (0xA75BA4, 0xC1002140, AEB_ROWS),
                              (AVAILABILITY_POINTER, ORIGINAL_AVAILABILITY_ROWS, AVAILABILITY_ROWS)):
        if struct.unpack_from("<I", stock, address - MAIN_BASE)[0] != old:
            raise ValueError(f"Unexpected native Fn table field {address:#x}")
        struct.pack_into("<I", main, address - MAIN_BASE, new)
    extension = bytearray(data[FN_ROWS - DATA_BASE:FN_ROWS - DATA_BASE + 108])
    # Existing icon1AC is the native generic Fn graphic, not an action code.
    extension.extend(words(0x00030009, 0x1AC, 0xC2))
    for index in range(5):
        icon = 0x25A if index == 0 else 0x1AC
        title = 0xC3 + index if index < 4 else 0x320
        extension.extend(words((index + 1) << 16 | index, icon, title))
    if len(extension) != 180:
        raise AssertionError("Fn row append size differs")
    table_offset = ORIGINAL_AVAILABILITY_ROWS - DATA_BASE
    original_availability = data[table_offset:table_offset + 23 * 16]
    if words(25, 0xFFFF, 0, 0) != original_availability[-16:]:
        raise ValueError("Unexpected native Fn availability sentinel")
    extension.extend(original_availability[:-16])
    for index in range(4):
        extension.extend(words(22, index, availability_entry, 0))
    extension.extend(original_availability[-16:])
    if len(extension) != 612:
        raise AssertionError("Fn data append size differs")
    code = bytes(main[CODE_ISLAND - MAIN_BASE:TEXT_HOOK - MAIN_BASE + len(helper)])
    plan = {"text_execution_address": hex(CODE_ISLAND), "text_bytes": len(code),
            "text_original_end": hex(CODE_ISLAND), "data_original_end": hex(DATA_END),
            "data_bytes": len(extension), "fn_rows_address": hex(FN_NEW_ROWS),
            "aeb_rows_address": hex(AEB_ROWS), "availability_rows_address": hex(AVAILABILITY_ROWS),
            "availability_helper_address": hex(availability_entry), "text_content_hex": code.hex(),
            "data_copy": {"source_address": hex(FN_ROWS), "length": 108},
            "data_fn_original_content_hex": bytes(extension[108:180]).hex(),
            "data_availability_copy": {"source_address": hex(ORIGINAL_AVAILABILITY_ROWS), "length": 352},
            "data_availability_original_content_hex": bytes(extension[532:596]).hex(),
            "data_availability_sentinel_copy": {"source_address": hex(ORIGINAL_AVAILABILITY_ROWS + 352), "length": 16},
            "layout_metadata_applied": False}
    return bytes(main), data + bytes(extension), plan


def fn_arm(main: bytes, data: bytes, language: int = 1):
    uc = ui_arm(main, data[:SECTIONS["data"]["expanded_bytes"]], language)
    uc.mem_write(DATA_BASE, data)
    return uc


def builder(main: bytes, data: bytes, frame: int, index: int, language: int = 1,
            gray_states: tuple[int, ...] = (0,) * 7) -> dict:
    uc = fn_arm(main, data, language)
    # The native builder accepts type, cursor, output records and an optional
    # per-choice disabled-state pointer. Zero keeps that optional path absent.
    uc.mem_write(OUTPUT, bytes(7 * 20))
    gray_pointer = struct.unpack_from("<I", main, 0x27CAAC - MAIN_BASE)[0]
    uc.mem_write(gray_pointer, words(*gray_states))
    for reg, value in ((UC_ARM_REG_R0, frame), (UC_ARM_REG_R1, index),
                       (UC_ARM_REG_R2, OUTPUT), (UC_ARM_REG_R3, 0),
                       (UC_ARM_REG_LR, RETURN)):
        uc.reg_write(reg, value)
    uc.emu_start(0x27BF04, RETURN, count=20000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native Fn list builder did not return")
    pointer = uc.reg_read(UC_ARM_REG_R0)
    result = []
    for row in range(7):
        content = bytes(uc.mem_read(pointer + row * 20, 20))
        item = bytes(uc.mem_read(OUTPUT + row * 20, 20))
        kind, extra, flags = struct.unpack_from("<3I", item, 8)
        decoded = None
        if kind == 2:
            units = [struct.unpack_from("<H", content, 4 + j * 2)[0] for j in range(8)]
            if 0 not in units:
                raise AssertionError("Text content has no bounded UTF16 terminator")
            decoded = bytes(content[4:4 + units.index(0) * 2]).decode("utf-16le")
        result.append({"kind": kind, "content_word": struct.unpack_from("<I", content)[0],
                       "text": decoded, "extra": extra, "flags": flags,
                       "content_hex": content.hex()})
    return {"frame": frame, "cursor": index, "language": language,
            "content_pointer": hex(pointer), "rows": result}


def availability(main: bytes, data: bytes, frame: int, dial: int = 2,
                 photo_status: int = 2) -> list[int]:
    uc = fn_arm(main, data)
    uc.mem_write(0xC1C005FC + 0xA8, b"\1")
    uc.mem_write(0xC1CFBCD9, b"\0")
    uc.mem_write(0xC1C10045, bytes([dial]))
    uc.mem_write(0xC1C0D330, bytes([photo_status]))
    uc.reg_write(UC_ARM_REG_R0, frame)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x27CE40, RETURN, count=20000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native Fn availability builder did not return")
    return list(struct.unpack("<7I", bytes(uc.mem_read(0xC1C884E0, 28))))


def selection_transition(main: bytes, data: bytes, frame: int, index: int) -> tuple[int, int]:
    """Run the complete native select-edge block up to popup construction."""
    uc = fn_arm(main, data)
    frame_pointer, cursor_pointer = WORK_BASE + 0x6000, WORK_BASE + 0x6004
    uc.mem_write(frame_pointer, words(frame))
    uc.mem_write(cursor_pointer, words(index))
    uc.reg_write(UC_ARM_REG_R7, frame_pointer)
    uc.reg_write(UC_ARM_REG_FP, cursor_pointer)
    uc.emu_start(0x27DC34, 0x27DD18, count=4000)
    if uc.reg_read(UC_ARM_REG_PC) != 0x27DD18:
        raise RuntimeError("Native Fn select edge did not reach popup constructor")
    return struct.unpack("<I", bytes(uc.mem_read(frame_pointer, 4)))[0], uc.reg_read(UC_ARM_REG_CPSR) & 0xF0000000


def navigate(main: bytes, data: bytes, frame: int, cursor: int, direction: int,
             gray_states: list[int]) -> int:
    uc = fn_arm(main, data)
    uc.mem_write(0xC1D00AA8, words(frame, cursor))
    uc.mem_write(0xC1C884E0, words(*gray_states))
    uc.reg_write(UC_ARM_REG_R0, direction)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    uc.emu_start(0x27DD60, RETURN, count=10000)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise RuntimeError("Native Fn cursor movement did not return")
    return struct.unpack("<I", bytes(uc.mem_read(0xC1D00AAC, 4)))[0]


def source_journal(stock: bytes, data: bytes) -> dict:
    main, expanded, plan = candidate_sources(stock, data)
    addresses = ((0x27D904, 4), (0xA75E49, 1), (0x27DC44, 4), (0x1D5530, 4),
                 (0x74DC30, 4), (0x27C180, 4), (0xA75AE8, 4), (0xA75B4C, 4),
                 (0xA75B40, 4), (0xA75BA4, 4), (AVAILABILITY_POINTER, 4))
    patches = [{"offset": hex(address - MAIN_BASE),
                "expected": stock[address - MAIN_BASE:address - MAIN_BASE + length].hex(),
                "replacement": main[address - MAIN_BASE:address - MAIN_BASE + length].hex()}
               for address, length in addresses]
    fragments = [{"source_domain": "runtime.data", "offset": hex(FN_ROWS - DATA_BASE), "length": 108},
                 {"hex": plan["data_fn_original_content_hex"]},
                 {"source_domain": "runtime.data", "offset": hex(ORIGINAL_AVAILABILITY_ROWS - DATA_BASE), "length": 352},
                 {"hex": plan["data_availability_original_content_hex"]},
                 {"source_domain": "runtime.data", "offset": hex(ORIGINAL_AVAILABILITY_ROWS - DATA_BASE + 352), "length": 16}]
    rebuilt = b"".join(bytes.fromhex(fragment["hex"]) if "hex" in fragment else
                       data[int(fragment["offset"], 0):int(fragment["offset"], 0) + fragment["length"]]
                       for fragment in fragments)
    if rebuilt != expanded[len(data):]:
        raise AssertionError("Source fragment journal differs from the emulated append")
    changed = {index for index, (old, new) in enumerate(zip(stock, main)) if old != new}
    declared = {address - MAIN_BASE + index for address, length in addresses for index in range(length)}
    declared.update(range(CODE_ISLAND - MAIN_BASE, CODE_ISLAND - MAIN_BASE + plan["text_bytes"]))
    if not changed <= declared:
        raise AssertionError("Fn source journal omits a main-image edit")
    return {"target": "COOLPIX B700 official V1.6 firmware.bin",
            "purpose": "UNFLASHED tenth Fn assignment: native exposure bracketing picker with P/S/A availability guard",
            "domain": "multi", "input_main_sha256": MAIN_SHA256,
            "input_runtime_data_sha256": hashlib.sha256(data).hexdigest(),
            "components": [{"domain": "main", "patches": patches}],
            "extensions": [{"section": "text", "relative_offset": "0x0", "content_hex": plan["text_content_hex"]},
                           {"section": "data", "relative_offset": "0x0", "fragments": fragments}],
            "hardware_tested": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--plan-json", type=Path)
    parser.add_argument("--journal", type=Path)
    args = parser.parse_args()
    stock = args.main.read_bytes()
    if hashlib.sha256(stock).hexdigest() != MAIN_SHA256:
        parser.error("Expected exact official V1.6 main.payload")
    sections, _ = extract_sections(stock)
    candidate, data, plan = candidate_sources(stock, sections["data"])
    cases = [builder(candidate, data, 22, index) for index in range(5)]
    for case in cases:
        active = [row for row in case["rows"] if row["kind"]]
        if [row["kind"] for row in active] != [1, 2, 2, 2, 1]:
            raise AssertionError(case)
        if [row["text"] for row in active[1:4]] != ["\u00b10.3", "\u00b10.7", "\u00b11.0"]:
            raise AssertionError(case)
        if [active[0]["content_word"], active[4]["content_word"]] != [0x25A, 0x1AC]:
            raise AssertionError(case)
    availability_cases = []
    for dial in range(9):
        for status in range(4):
            gray = availability(candidate, data, 22, dial, status)
            expected = [0 if dial in (2, 4, 5) and status == 2 else 1] * 4 + [0, 0, 0]
            if gray != expected:
                raise AssertionError((dial, status, gray, expected))
            availability_cases.append({"dial_fixture_index": dial, "photo_status_fixture": status,
                                       "native_gray_states": gray})
    locale_cases = []
    for language in range(37):
        case = builder(candidate, data, 22, 2, language)
        text_rows = [row["text"] for row in case["rows"] if row["kind"] == 2]
        expected = [resource_text(stock, sections["data"], number, language)["text"]
                    for number in (0xC4, 0xC5, 0xC6)]
        if text_rows != expected or any(len(text) != 4 for text in expected):
            raise AssertionError((language, text_rows, expected))
        locale_cases.append({"language_table_index": language, "picker_strings": text_rows})
    regression_cases = []
    counts = struct.unpack_from("<25I", stock, 0xA75AE8 - MAIN_BASE)
    for frame in range(1, 22):
        # Include zero-count WB placeholders to protect their existing paths.
        for index in range(max(1, counts[frame])):
            before = builder(stock, sections["data"], frame, index)
            after = builder(candidate, data, frame, index)
            if before != after:
                raise AssertionError(("existing Fn popup changed", frame, index, before, after))
            regression_cases.append({"frame": frame, "cursor": index})
    select_cases = []
    for frame in range(25):
        for index in range(10):
            before = selection_transition(stock, sections["data"], frame, index)
            after = selection_transition(candidate, data, frame, index)
            if frame == 0 and index == 9:
                if before[0] != 10 or after[0] != 22 or before[1] != after[1]:
                    raise AssertionError((frame, index, before, after))
            elif before != after:
                raise AssertionError((frame, index, before, after))
            select_cases.append({"old_frame": frame, "cursor": index,
                                 "stock_next_frame": before[0], "candidate_next_frame": after[0]})
    navigation_cases = []
    for unavailable in (False, True):
        gray = [int(unavailable)] * 4 + [0, 0, 0]
        for cursor in range(5):
            for direction in (8, 9):
                after = navigate(candidate, data, 22, cursor, direction, gray)
                expected = 4 if unavailable else (cursor + (-1 if direction == 8 else 1)) % 5
                if after != expected:
                    raise AssertionError((unavailable, cursor, direction, after))
                navigation_cases.append({"aeb_unavailable": unavailable, "cursor": cursor,
                                         "direction_code": direction, "next_cursor": after})
    report = {"scope": "native Fn list builder with proposed actual runtime rows; no hardware test",
              "emulated_cpu": "ARM926", "external_call_stubs_used": False,
              "append_plan": plan, "aeb_picker_cases": cases,
              "native_availability_cases": availability_cases,
              "native_localized_picker_cases": locale_cases,
              "existing_native_popup_builder_regression_cases": regression_cases,
              "complete_selection_block_cases": select_cases,
              "existing_white_balance_subdialog_edges_preserved": True,
              "native_navigation_and_disabled_row_skip_cases": navigation_cases,
              "hardware_tested": False, "flashable_package_written": False}
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    if args.plan_json:
        args.plan_json.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    if args.journal:
        args.journal.write_text(json.dumps(source_journal(stock, sections["data"]), indent=2) + "\n", encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
