"""Synthetic linked-section allocation tests; no Nikon bytes are bundled."""

import hashlib
import os
import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from b700poc import layout_extensions as layout


def fixture():
    main = bytearray(0x1000)
    main[0x800:0x9FC] = b"\x33" * 0x1FC
    main[0xC00:0xC80] = b"\x44" * 0x80
    main[0xE00:0xE20] = b"\x55" * 0x20
    main[0xF00:0xF20] = b"\x66" * 0x20
    names = (".secinfo", ".text", ".ROM.text", ".rodata", ".ROM.rodata",
             ".data", ".ROM.data", ".prog", ".ROM.prog")
    offsets = {name: 0x400 + 24 * index for index, name in enumerate(names)}
    fields = {
        ".secinfo": (0x400, 0x300, 0x22, 0),
        ".text": (0x800, 0x1FC, 0x21, 0),
        ".ROM.text": (0x10000800, 0x1FC, 0x21, offsets[".text"]),
        ".rodata": (0xC00, 0x80, 0x22, 0),
        ".ROM.rodata": (0x10000C00, 0x80, 0x22, offsets[".rodata"]),
        ".data": (0x20000000, 16, 0x2A, 0),
        ".ROM.data": (0x10000E00, 0x20, 2, offsets[".data"]),
        ".prog": (0x20000040, 16, 0x21, 0),
        ".ROM.prog": (0x10000F00, 0x20, 1, offsets[".prog"]),
    }
    cursor = 0x400 + 24 * len(names)
    for index, name in enumerate(names):
        encoded = name.encode("ascii") + b"\0"
        main[cursor:cursor + len(encoded)] = encoded
        next_pointer = offsets[names[index + 1]] if index + 1 < len(names) else 0
        struct.pack_into("<6I", main, offsets[name], next_pointer, cursor, *fields[name])
        cursor += len(encoded)
    model = {"main_base": 0, "rom_bias": 0x10000000,
             "secinfo_offset": 0x400, "secinfo_bytes": 0x300,
             "secinfo_sha256": hashlib.sha256(main[0x400:0x700]).hexdigest(), "descriptor_count": len(names),
             "text": {"name": ".text", "rom_name": ".ROM.text", "next_name": ".rodata",
                      "linked_base": 0x800, "bytes": 0x1FC, "flags": 0x21, "rom_flags": 0x21},
             "data": {"name": ".data", "rom_name": ".ROM.data", "next_name": ".prog",
                      "linked_base": 0x20000000, "bytes": 16, "flags": 0x2A, "rom_flags": 2},
             "prog_bytes": 16}
    expanded = {"data": bytes(range(16)), "prog": b"\x22" * 16}
    return bytes(main), expanded, model, offsets


def allocation(section, offset, content, owner="fixture"):
    return {"section": section, "relative_offset": offset, "content": content, "owner": owner}


class LayoutExtensionsTests(unittest.TestCase):
    def test_both_lengths_gaps_and_existing_logical_prefix_are_preserved(self):
        main, expanded, model, offsets = fixture()
        # Logical runtime edits made by the caller must survive an allocation.
        expanded["data"] = b"\xaa" + expanded["data"][1:]
        original_expanded = dict(expanded)
        specs = [allocation("text", 0, b"\x11\x22\x33\x44" * 2),
                 allocation("data", 8, b"ABCD")]
        with patch.object(layout, "_MODEL", model):
            changed, data, report = layout.apply_extensions(main, expanded, specs)
        self.assertEqual(len(changed), len(main))
        self.assertEqual(changed[0x9FC:0xA04], b"\x11\x22\x33\x44" * 2)
        self.assertEqual(struct.unpack_from("<I", changed, offsets[".text"] + 12)[0], 0x204)
        self.assertEqual(struct.unpack_from("<I", changed, offsets[".ROM.text"] + 12)[0], 0x204)
        self.assertEqual(struct.unpack_from("<I", changed, offsets[".data"] + 12)[0], 28)
        self.assertEqual(changed[offsets[".ROM.data"] + 12:offsets[".ROM.data"] + 16],
                         main[offsets[".ROM.data"] + 12:offsets[".ROM.data"] + 16])
        self.assertEqual(data["data"], expanded["data"] + bytes(8) + b"ABCD")
        self.assertEqual(data["prog"], expanded["prog"])
        self.assertEqual(expanded, original_expanded)
        self.assertEqual(report["modified_runtime_sections"], ["data"])
        self.assertEqual(report["extensions"]["text"]["nand"]["added_sector_count"], 1)
        self.assertEqual(report["extensions"]["data"]["unallocated_gap_bytes_zero_filled"], 8)
        expected_ranges = [(offsets[name] + 12, offsets[name] + 16)
                           for name in (".text", ".ROM.text", ".data")] + [(0x9FC, 0xA04)]
        self.assertEqual(report["allowed_main_ranges"], sorted(expected_ranges))
        allowed = {index for start, end in expected_ranges for index in range(start, end)}
        self.assertTrue(all(before == after for index, (before, after) in enumerate(zip(main, changed)) if index not in allowed))

    def test_identical_overlap_merges_and_contradiction_is_rejected(self):
        main, expanded, model, _ = fixture()
        with patch.object(layout, "_MODEL", model):
            _, changed, report = layout.apply_extensions(main, expanded,
                                                        [allocation("data", 0, b"ABCD", "a"),
                                                         allocation("data", 2, b"CDEF", "b")])
            self.assertEqual(changed["data"][16:], b"ABCDEF")
            self.assertEqual(report["extensions"]["data"]["identical_shared_byte_count"], 2)
            with self.assertRaisesRegex(ValueError, "Contradictory"):
                layout.apply_extensions(main, expanded, [allocation("data", 0, b"ABCD", "a"),
                                                        allocation("data", 2, b"ZZ", "b")])

    def test_allocation_can_fill_exact_gap_but_not_cross_next_section(self):
        main, expanded, model, _ = fixture()
        with patch.object(layout, "_MODEL", model):
            _, data, report = layout.apply_extensions(main, expanded,
                                                     [allocation("text", 0, bytes(0x204)),
                                                      allocation("data", 0, bytes(48))])
            self.assertEqual(report["extensions"]["text"]["new_linked_end"], "0xc00")
            self.assertEqual(len(data["data"]), 64)
            for spec in (allocation("text", 0, bytes(0x208)), allocation("data", 0, bytes(49))):
                with self.subTest(section=spec["section"]):
                    with self.assertRaisesRegex(ValueError, "overlap"):
                        layout.apply_extensions(main, expanded, [spec])

    def test_nonzero_original_padding_is_rejected_even_beyond_current_allocation(self):
        main, expanded, model, _ = fixture()
        changed = bytearray(main)
        changed[0xAF0] = 1
        with patch.object(layout, "_MODEL", model):
            with self.assertRaisesRegex(ValueError, "padding"):
                layout.apply_extensions(bytes(changed), expanded, [allocation("text", 0, bytes(4))])

    def test_metadata_changes_wrong_lengths_and_second_application_fail(self):
        main, expanded, model, offsets = fixture()
        changed = bytearray(main)
        changed[offsets[".data"] + 8] ^= 1
        with patch.object(layout, "_MODEL", model):
            with self.assertRaisesRegex(ValueError, "metadata"):
                layout.apply_extensions(bytes(changed), expanded, [])
            with self.assertRaisesRegex(ValueError, "lengths"):
                layout.apply_extensions(main, {**expanded, "data": expanded["data"] + b"x"}, [])
            applied, new_data, _ = layout.apply_extensions(main, expanded, [allocation("data", 0, b"x")])
            with self.assertRaisesRegex(ValueError, "metadata"):
                layout.apply_extensions(applied, new_data, [allocation("data", 0, b"x")])

    def test_link_cycle_and_wrong_rom_target_fail_even_with_a_repinned_test_fingerprint(self):
        main, expanded, model, offsets = fixture()
        for address, target in ((offsets[".ROM.prog"], offsets[".secinfo"]),
                                (offsets[".ROM.data"] + 20, offsets[".text"])):
            changed = bytearray(main)
            struct.pack_into("<I", changed, address, target)
            repinned = {**model, "secinfo_sha256": hashlib.sha256(changed[0x400:0x700]).hexdigest()}
            with self.subTest(address=address), patch.object(layout, "_MODEL", repinned):
                with self.assertRaisesRegex(ValueError, "cyclic|matching"):
                    layout.apply_extensions(bytes(changed), expanded, [])

    def test_bad_specs_are_rejected_and_an_empty_plan_is_a_noop(self):
        main, expanded, model, _ = fixture()
        bad = [allocation("prog", 0, b"abcd"), allocation("text", 1, b"abcd"),
               allocation("text", 0, b"abc"), allocation("data", -1, b"x"),
               allocation("data", True, b"x"), allocation("data", "0x0", b"x"),
               allocation("data", 0, b""), allocation("data", 0, b"x", "")]
        with patch.object(layout, "_MODEL", model):
            for spec in bad:
                with self.subTest(spec=spec):
                    with self.assertRaises(ValueError):
                        layout.apply_extensions(main, expanded, [spec])
            unchanged, data, report = layout.apply_extensions(main, expanded, [])
            self.assertEqual(unchanged, main)
            self.assertEqual(data, expanded)
            self.assertEqual(report["allowed_main_ranges"], [])


@unittest.skipUnless(os.environ.get("B700_MAIN_PAYLOAD"), "Requires the caller's private official main.payload")
class OfficialLayoutReadOnlyTest(unittest.TestCase):
    def test_real_layout_slot_fit_without_writing_a_firmware_file(self):
        from analysis.runtime_sections import extract_sections
        main = Path(os.environ["B700_MAIN_PAYLOAD"]).read_bytes()
        expanded, _ = extract_sections(main)
        before_hash = hashlib.sha256(main).hexdigest()
        specs = [allocation("text", 0, bytes.fromhex("0000a0e1") * 28, "synthetic_readonly_check"),
                 allocation("data", 0, bytes(180), "synthetic_readonly_check")]
        changed, data, report = layout.apply_extensions(main, expanded, specs)
        self.assertEqual(hashlib.sha256(main).hexdigest(), before_hash)
        self.assertEqual(report["section_descriptors_verified"], 44)
        self.assertEqual(report["extensions"]["text"]["new_linked_end"], "0x700c0c")
        self.assertEqual(report["extensions"]["text"]["nand"]["added_sector_count"], 1)
        self.assertEqual(report["extensions"]["data"]["new_linked_end"], "0xc10d14f8")
        self.assertEqual(len(changed), len(main))
        self.assertEqual(data["data"][:len(expanded["data"])], expanded["data"])


if __name__ == "__main__":
    unittest.main()
