"""Synthetic transform tests; no Nikon firmware required."""

import unittest

from b700poc.container import RECORD_NAMES, decode, encode, records


class ContainerTransformTests(unittest.TestCase):
    def test_round_trip(self):
        for count in (0, 16, 32, 256, 1024):
            plain = bytes((i * 29 + 7) & 0xFF for i in range(count))
            self.assertEqual(decode(encode(plain)), plain)
            self.assertEqual(encode(decode(plain)), plain)

    def test_rejects_incomplete_block(self):
        with self.assertRaises(ValueError):
            decode(b"incomplete")

    def test_record_identity_is_checked_against_header_not_assigned_blindly(self):
        # Synthetic container records, not copied firmware headers.
        chunks = []
        for index, name in enumerate(RECORD_NAMES):
            payload = bytes([index]) * 16
            prefix = "" if name == "main" else name + " "
            line = f"{prefix}LENGTH=16 SUM={sum(payload)}\r\n".encode("ascii")
            chunks.append(line.ljust(256, b"\0") + payload)
        plain = b"".join(chunks)
        parsed, tail = records(plain)
        self.assertEqual([r.name for r in parsed], ["main", "NDATA", "IPL", "PTBL", "A9262", "VRM"])
        self.assertEqual(tail, b"")
        wrong = plain[:272] + plain[272:].replace(b"NDATA", b"WRONG", 1)
        with self.assertRaisesRegex(ValueError, "identity"):
            records(wrong)


if __name__ == "__main__":
    unittest.main()
