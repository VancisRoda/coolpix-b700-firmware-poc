"""Synthetic transform tests; no Nikon firmware required."""

import unittest

from b700poc.container import decode, encode


class ContainerTransformTests(unittest.TestCase):
    def test_round_trip(self):
        for count in (0, 16, 32, 256, 1024):
            plain = bytes((i * 29 + 7) & 0xFF for i in range(count))
            self.assertEqual(decode(encode(plain)), plain)
            self.assertEqual(encode(decode(plain)), plain)

    def test_rejects_incomplete_block(self):
        with self.assertRaises(ValueError):
            decode(b"incomplete")


if __name__ == "__main__":
    unittest.main()
