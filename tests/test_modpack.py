"""Conflict and corruption checks for combined firmware journals; synthetic bytes only."""

import unittest

from b700poc.modpack import journal_writes, merge_writes, resolve_features


class ModpackTests(unittest.TestCase):
    def test_identical_shared_edit_is_allowed_but_contradiction_rejected(self):
        writes, owners = merge_writes({"a": {1: 8, 2: 9}, "b": {1: 8, 3: 7}})
        self.assertEqual(writes, {1: 8, 2: 9, 3: 7})
        self.assertEqual(owners[1], ["a", "b"])
        with self.assertRaisesRegex(ValueError, "Contradictory"):
            merge_writes({"a": {1: 8}, "b": {1: 9}})

    def test_dependencies_and_one_way_conflicts(self):
        catalog = {"features": {"a": {"requires": ["b"]}, "b": {},
                                "c": {"conflicts": ["b"]}}}
        self.assertEqual(resolve_features(catalog, ["a"]), ["a", "b"])
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            resolve_features(catalog, ["c", "a"])
        catalog["features"]["b"]["requires"] = ["a"]
        with self.assertRaisesRegex(ValueError, "cycle"):
            resolve_features(catalog, ["a"])

    def test_journal_cannot_patch_unexpected_or_out_of_bounds_bytes(self):
        main = b"\x10\x20\x30\x40"
        good = {"offset": "0x1", "expected": "2030", "replacement": "2099"}
        self.assertEqual(journal_writes(main, [good]), {2: 0x99})
        with self.assertRaisesRegex(ValueError, "expected bytes"):
            journal_writes(main, [{**good, "expected": "2130"}])
        with self.assertRaisesRegex(ValueError, "outside"):
            journal_writes(main, [{**good, "offset": "0x3"}])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            journal_writes(main, [good, good])


if __name__ == "__main__":
    unittest.main()
