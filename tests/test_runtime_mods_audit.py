"""Independent regression cases using synthetic containers and runtime slots.

These exercise whole composition/section boundaries, not Nikon firmware or
the expected output strings. Two rejection tests reproduce audit findings.
"""

import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from analysis.lzss_repack_lab import compress_lzss
from analysis.runtime_sections import decompress_lzss
from b700poc import modpack, runtime_mods
from b700poc.container import RECORD_NAMES, encode, replace_main


def runtime_fixture():
    main = bytearray(b"\xa5" * 1024)
    data = bytes(range(128))
    prog = b"SYNTHETIC-PROGRAM-ONLY" * 8
    sections = {}
    for name, descriptor, ram_descriptor, start, destination, expanded in (
        ("data", 0x20, 0x40, 0x100, 0xC0CEB800, data),
        ("prog", 0x60, 0x80, 0x200, 0xC10D1800, prog),
    ):
        packed = compress_lzss(expanded)
        struct.pack_into("<6I", main, descriptor,
                         0, 0, 0x100C0000 + start, len(packed), 1, 0xC0000 + ram_descriptor)
        struct.pack_into("<6I", main, ram_descriptor, 0, 0, destination, len(expanded), 0, 0)
        main[start:start + len(packed)] = packed
        sections[name] = {"descriptor_offset": descriptor, "file_offset": start,
                          "compressed_bytes": len(packed), "linked_base": destination,
                          "expanded_bytes": len(expanded),
                          "expanded_sha256": hashlib.sha256(expanded).hexdigest()}
    return bytes(main), {"data": data, "prog": prog}, sections


def synthetic_container(main):
    chunks = []
    for index, name in enumerate(RECORD_NAMES):
        payload = main if index == 0 else bytes([index]) * 32
        prefix = "" if name == "main" else name + " "
        header = f"{prefix}LENGTH={len(payload)} SUM={sum(payload)}\r\n".encode("ascii")
        chunks.append(header.ljust(256, b"\0") + payload)
    return b"".join(chunks)


class RuntimeLayoutAudit(unittest.TestCase):
    def test_valid_repack_preserves_other_slot_and_bytes_after_repacked_stream(self):
        source, expanded, sections = runtime_fixture()
        with patch.object(runtime_mods, "SECTIONS", sections):
            rebuilt, report = runtime_mods.rebuild_main(source, expanded, {"runtime.data": {1: 0}})
        meta = sections["data"]
        packed_length = struct.unpack_from("<I", rebuilt, meta["descriptor_offset"] + 12)[0]
        actual = decompress_lzss(rebuilt[meta["file_offset"]:meta["file_offset"] + packed_length], len(expanded["data"]))
        expected = bytearray(expanded["data"])
        expected[1] = 0
        self.assertEqual(actual, bytes(expected))
        other = sections["prog"]
        self.assertEqual(rebuilt[other["file_offset"]:other["file_offset"] + other["compressed_bytes"]],
                         source[other["file_offset"]:other["file_offset"] + other["compressed_bytes"]])
        self.assertEqual(rebuilt[meta["file_offset"] + packed_length:], source[meta["file_offset"] + packed_length:])
        self.assertTrue(report["runtime.data"]["fits_original_compressed_allocation"])

    def test_raw_edit_to_unmodified_runtime_program_slot_is_rejected(self):
        source, expanded, sections = runtime_fixture()
        offset = sections["prog"]["file_offset"] + 2
        writes = {"main": {offset: source[offset] ^ 1}, "runtime.data": {1: 0}}
        with patch.object(runtime_mods, "SECTIONS", sections):
            with self.assertRaises(ValueError):
                runtime_mods.rebuild_main(source, expanded, writes)

    def test_all_runtime_layout_descriptor_fields_are_reserved(self):
        source, expanded, sections = runtime_fixture()
        # Source, link, flags and linked-RAM destination/length changes must not
        # be silently combined with a source-slot repack for a different layout.
        protected = (0x20 + 8, 0x20 + 16, 0x20 + 20,
                     0x40 + 8, 0x40 + 12, 0x40 + 16,
                     0x60 + 8, 0x60 + 12, 0x60 + 20,
                     0x80 + 8, 0x80 + 12)
        with patch.object(runtime_mods, "SECTIONS", sections):
            for offset in protected:
                with self.subTest(offset=offset):
                    with self.assertRaises(ValueError):
                        runtime_mods.rebuild_main(source, expanded,
                                                 {"main": {offset: source[offset] ^ 1}, "runtime.data": {1: 0}})


class DeclaredSpanAudit(unittest.TestCase):
    def test_pure_main_composition_reserves_slots_and_other_secinfo_records(self):
        source, _expanded, sections = runtime_fixture()
        main = bytearray(source + b"\xa5" * (0x1800 - len(source)))
        # A separate synthetic BSS record lies in the declared.secinfo block,
        # outside both runtime descriptors in the miniature SECTIONS map.
        struct.pack_into("<6I", main, 0x1398, 0, 0xC13B0, 0xC2000000, 0x100, 0xC, 0)
        main[0x13B0:0x13B5] = b".bss\0"
        plain = synthetic_container(bytes(main))
        stock = encode(plain)
        offsets = (sections["prog"]["file_offset"] + 2,
                   sections["data"]["descriptor_offset"] + 16,
                   0x1398 + 8)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for offset in offsets:
                with self.subTest(offset=offset):
                    changed = bytearray(main)
                    changed[offset] ^= 1
                    journal = {"domain": "main", "patches": [{"offset": hex(offset),
                               "expected": bytes([main[offset]]).hex(), "replacement": bytes([changed[offset]]).hex()}],
                               "expected_output_sha256": hashlib.sha256(encode(replace_main(plain, bytes(changed)))).hexdigest()}
                    (root / "raw.json").write_text(json.dumps(journal), encoding="utf-8")
                    catalog = {"features": {"raw": {"journal": "raw.json", "evidence_level": "synthetic_fixture",
                                                       "effect": "synthetic_fixture"}}}
                    with patch.object(modpack, "STOCK_BYTES", len(stock)), \
                            patch.object(modpack, "STOCK_SHA256", hashlib.sha256(stock).hexdigest()), \
                            patch.object(runtime_mods, "SECTIONS", sections):
                        with self.assertRaisesRegex(ValueError, "reserved|layout"):
                            modpack.compose(stock, catalog, ["raw"], root=root)

    def test_catalog_and_journal_domains_must_agree(self):
        main, expanded, sections = runtime_fixture()
        plain = synthetic_container(main)
        stock = encode(plain)
        changed = bytes([main[0] ^ 1]) + main[1:]
        entry = {"offset": "0x0", "expected": main[:1].hex(), "replacement": changed[:1].hex()}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal = {"domain": "runtime.data", "input_sha256": hashlib.sha256(expanded["data"]).hexdigest(),
                       "patches": [entry],
                       "expected_output_sha256": hashlib.sha256(encode(replace_main(plain, changed))).hexdigest()}
            (root / "mismatched.json").write_text(json.dumps(journal), encoding="utf-8")
            catalog = {"features": {"mismatched": {"domain": "main", "journal": "mismatched.json",
                                                    "evidence_level": "synthetic_fixture", "effect": "synthetic_fixture"}}}
            with patch.object(modpack, "STOCK_BYTES", len(stock)), \
                    patch.object(modpack, "STOCK_SHA256", hashlib.sha256(stock).hexdigest()), \
                    patch.object(runtime_mods, "SECTIONS", sections):
                with self.assertRaisesRegex(ValueError, "domain"):
                    modpack.compose(stock, catalog, ["mismatched"], root=root)

    def test_two_solo_pins_cannot_create_a_third_undeclared_instruction_span(self):
        source, _expanded, sections = runtime_fixture()
        main = b"\x11\x22\x33\x44" + source[4:]
        plain = synthetic_container(main)
        stock = encode(plain)
        entries = {
            "a": {"offset": "0x0", "expected": "11223344", "replacement": "19223344"},
            "b": {"offset": "0x0", "expected": "11223344", "replacement": "112a3344"},
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = {"features": {}}
            for name, entry in entries.items():
                solo_main = bytes.fromhex(entry["replacement"]) + main[4:]
                solo = encode(replace_main(plain, solo_main))
                journal = {"domain": "main", "patches": [entry],
                           "expected_output_sha256": hashlib.sha256(solo).hexdigest()}
                (root / f"{name}.json").write_text(json.dumps(journal), encoding="utf-8")
                catalog["features"][name] = {"journal": f"{name}.json",
                                              "evidence_level": "synthetic_fixture", "effect": "synthetic_fixture"}
            with patch.object(modpack, "STOCK_BYTES", len(stock)), \
                    patch.object(modpack, "STOCK_SHA256", hashlib.sha256(stock).hexdigest()), \
                    patch.object(runtime_mods, "SECTIONS", sections):
                with self.assertRaises(ValueError):
                    modpack.compose(stock, catalog, ["a", "b"], root=root)


class CodecKnownAnswerAudit(unittest.TestCase):
    def test_literal_and_overlapping_history_known_answers(self):
        # Manually encoded format vectors, independent of the encoder search.
        vectors = ((b"\x01A\xff", b"A"),
                   (b"\x07ABC\xff", b"ABC"),
                   (b"\x01A\xee\xf2\xff", b"AAAAAA"),
                   (b"\x00\xed\xf0\xff", b"\0\0\0"))
        for packed, expected in vectors:
            self.assertEqual(decompress_lzss(packed, len(expected)), expected)
        self.assertEqual(compress_lzss(b"ABC"), b"\x07ABC\xff")


if __name__ == "__main__":
    unittest.main()
