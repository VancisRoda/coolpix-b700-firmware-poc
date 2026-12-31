"""Independent bounded LZSS encoder and fixed-section fit experiment.

The input remains the caller's own official image. Reports contain sizes/hashes,
not firmware or resource bytes. Repacking initialized RAM sections is an offline
foundation; it does not establish that a modified image will boot.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path

try:
    from .runtime_sections import SECTIONS, decompress_lzss, extract_sections
except ImportError:  # Direct script invocation.
    from runtime_sections import SECTIONS, decompress_lzss, extract_sections


def compress_lzss(data: bytes, max_candidates: int = 128) -> bytes:
    """Greedy 4-KiB-ring LZSS, 3..18-byte matches and LSB-first flag groups.

    Position q in the uncompressed stream corresponds to ring slot
    (0xfee + q) & 0xfff. Negative positions model the initially zeroed ring.
    Comparing against the original input also verifies overlapping matches.
    A bounded three-byte hash chain limits both memory use and search work.
    """
    if not 0 < len(data) <= 16 * 1024 * 1024 or not 1 <= max_candidates <= 4096:
        raise ValueError("Invalid encoder input size or match-search bound")
    prefix = 4096
    source = bytes(prefix) + data
    chains: dict[bytes, collections.deque[int]] = {}

    def key(position: int) -> bytes:
        return source[prefix + position:prefix + position + 3]

    def add(position: int) -> None:
        if position + 3 <= len(data):
            chains.setdefault(key(position), collections.deque()).append(position)

    def expire(position: int) -> None:
        bucket_key = key(position)
        bucket = chains.get(bucket_key)
        if bucket is not None and bucket[0] == position:
            bucket.popleft()
            if not bucket:
                del chains[bucket_key]

    for position in range(-4096, 0):
        add(position)
    result = bytearray()
    position = 0
    while position < len(data):
        flag_position = len(result)
        result.append(0)
        for bit in range(8):
            if position >= len(data):
                break
            best_position, best_length = 0, 0
            maximum = min(18, len(data) - position)
            if maximum >= 3:
                bucket = chains.get(key(position), ())
                checked = 0
                for previous in reversed(bucket):
                    if previous < position - 4096:
                        break
                    checked += 1
                    count = 3
                    while count < maximum and source[prefix + previous + count] == data[position + count]:
                        count += 1
                    if count > best_length:
                        best_position, best_length = previous, count
                    if count == maximum or checked >= max_candidates:
                        break
            if best_length >= 3:
                ring = (0xFEE + best_position) & 0xFFF
                result.extend((ring & 0xFF, ((ring >> 4) & 0xF0) | (best_length - 3)))
                consumed = best_length
            else:
                result[flag_position] |= 1 << bit
                result.append(data[position])
                consumed = 1
            for next_position in range(position, position + consumed):
                # At position p, the source p-4096 remains valid for that token.
                # Expire it only after consuming p, then make p available.
                expire(next_position - 4096)
                add(next_position)
            position += consumed
    result.append(0xFF)  # Native section's required trailer.
    return bytes(result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--max-candidates", type=int, default=128)
    args = parser.parse_args()
    image = args.main.read_bytes()
    sections, source_report = extract_sections(image)
    report = {"scope": "unmodified initialized RAM sections: independent recompression and fixed-slot fit only",
              "camera_accessed": False, "firmware_built": False,
              "max_candidates": args.max_candidates, "sections": {}}
    for name in ("prog", "data"):
        expanded = sections[name]
        packed = compress_lzss(expanded, args.max_candidates)
        if decompress_lzss(packed, len(expanded)) != expanded:
            raise AssertionError(f"Encoder round trip failed for {name}")
        original = SECTIONS[name]
        slot_end = SECTIONS["prog"]["file_offset"] if name == "data" else len(image)
        capacity = slot_end - original["file_offset"]
        report["sections"][name] = {
            "expanded_sha256": hashlib.sha256(expanded).hexdigest(),
            "source_compressed_bytes": source_report["sections"][name]["compressed_bytes"],
            "new_compressed_bytes": len(packed), "available_slot_bytes": capacity,
            "fits_source_declared_size": len(packed) <= original["compressed_bytes"],
            "fits_before_next_section": len(packed) <= capacity,
            "uncompressed_roundtrip_identical": True,
            "encoder_output_sha256": hashlib.sha256(packed).hexdigest()}
        print(json.dumps({"section": name, **report["sections"][name]}), flush=True)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
