"""Synthetic literal, ring-wrap and overlapping-match tests; no Nikon bytes."""

import random
import unittest

from analysis.lzss_repack_lab import compress_lzss
from analysis.runtime_sections import decompress_lzss


class LzssTests(unittest.TestCase):
    def test_recompression_roundtrips_literals_overlap_and_window_wrap(self):
        rng = random.Random(19)
        random_bytes = bytes(rng.randrange(256) for _ in range(10000))
        for source in (b"a", b"ab", bytes(17000), b"abc" * 7000,
                       random_bytes, random_bytes + random_bytes[-4096:]):
            packed = compress_lzss(source)
            self.assertEqual(decompress_lzss(packed, len(source)), source)

    def test_truncated_stream_and_expansion_overrun_are_rejected(self):
        with self.assertRaises(ValueError):
            decompress_lzss(b"\x01", 1)
        with self.assertRaises(ValueError):
            decompress_lzss(b"\x00\x00\x0f\xff", 1)
        with self.assertRaises(ValueError):
            decompress_lzss(b"\x01a\x00", 1)


if __name__ == "__main__":
    unittest.main()
