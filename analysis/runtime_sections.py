"""Extract two ordinary LZSS runtime sections from official B700 V1.6.

The decoded update contains uncompressed ARM text/rodata plus compressed
initialized RAM data and a small RAM program. Their linked RAM addresses come
from the native section descriptors. No original image is distributed.

Run --main <official main.payload> to print metadata. Optional --extract-dir
explicitly writes the user's own decoded data.payload and prog.payload.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path


MAIN_BASE = 0x000C0000
MAIN_SHA256 = "3f1481123333d0e442bd5371d335b5983d6028d3c0f5f50c6e54d53c37c26da7"
SECTIONS = {
    "data": {
        "descriptor_offset": 0x1238,
        "file_offset": 0xC2B800,
        "compressed_bytes": 0x187FCD,
        "linked_base": 0xC0CEB800,
        "expanded_bytes": 0x3E5C44,
        "expanded_sha256": "bbdf8031b42c66ed15076b3f952712af36c6e315f598adcab8e9f1c8989b24d4",
    },
    "prog": {
        "descriptor_offset": 0x125C,
        "file_offset": 0xDB3800,
        "compressed_bytes": 0xA064,
        "linked_base": 0xC10D1800,
        "expanded_bytes": 0xF700,
        "expanded_sha256": "891bec45b482b28970c689ea0e4f64bc946724e731990f2f3c732e3a5f01a145",
    },
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decompress_lzss(packed: bytes, expected_size: int) -> bytes:
    """Decode bounded 4-KiB-ring LZSS with the native initial cursor 0xfee.

    Each flag byte describes eight tokens, least significant bit first.
    Literals have flag one; backreferences encode a 12-bit ring offset and a
    four-bit length minus three. Overlapping copies read the evolving ring.
    These ordinary LZSS parameters were also published for COOLPIX P610.
    """
    if not 0 < expected_size <= 16 * 1024 * 1024:
        raise ValueError("Unreasonable expanded size")
    dictionary = bytearray(4096)
    cursor = 0xFEE
    source = 0
    output = bytearray()

    def emit(value: int) -> None:
        nonlocal cursor
        if len(output) >= expected_size:
            raise ValueError("LZSS token exceeds the declared expanded size")
        output.append(value)
        dictionary[cursor] = value
        cursor = (cursor + 1) & 0xFFF

    while len(output) < expected_size:
        if source >= len(packed):
            raise ValueError("Truncated LZSS flags")
        flags = packed[source]
        source += 1
        for bit in range(8):
            if len(output) == expected_size:
                break
            if flags & (1 << bit):
                if source >= len(packed):
                    raise ValueError("Truncated LZSS literal")
                emit(packed[source])
                source += 1
            else:
                if source + 2 > len(packed):
                    raise ValueError("Truncated LZSS backreference")
                low, high = packed[source:source + 2]
                source += 2
                offset = low | ((high & 0xF0) << 4)
                for position in range((high & 0x0F) + 3):
                    emit(dictionary[(offset + position) & 0xFFF])
    if packed[source:] != b"\xff":
        raise ValueError("Unexpected LZSS section trailer")
    return bytes(output)


def c_string(image: bytes, address: int) -> str:
    offset = address - MAIN_BASE
    if not 0 <= offset < len(image):
        raise ValueError("Section-name pointer outside the image")
    end = image.find(b"\0", offset, offset + 64)
    if end < 0:
        raise ValueError("Unbounded section name")
    return image[offset:end].decode("ascii")


def extract_sections(image: bytes) -> tuple[dict[str, bytes], dict]:
    if sha256(image) != MAIN_SHA256:
        raise ValueError(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}")
    extracted = {}
    summary = {"main_sha256": MAIN_SHA256, "sections": {}}
    for name, expected in SECTIONS.items():
        _next, label, source, packed_size, flags, link = struct.unpack_from(
            "<6I", image, expected["descriptor_offset"])
        _next_ram, ram_label, destination, expanded_size, ram_flags, _link = struct.unpack_from(
            "<6I", image, link - MAIN_BASE)
        if c_string(image, label) != f".ROM.{name}" or c_string(image, ram_label) != f".{name}":
            raise ValueError(f"Unexpected {name} section names")
        offset = source - 0x10000000 - MAIN_BASE
        if (offset, packed_size, destination, expanded_size) != (
            expected["file_offset"], expected["compressed_bytes"],
            expected["linked_base"], expected["expanded_bytes"]):
            raise ValueError(f"Unexpected {name} section mapping")
        packed = image[offset:offset + packed_size]
        if len(packed) != packed_size:
            raise ValueError(f"Truncated {name} section")
        expanded = decompress_lzss(packed, expanded_size)
        if sha256(expanded) != expected["expanded_sha256"]:
            raise ValueError(f"Unexpected expanded {name} SHA-256")
        extracted[name] = expanded
        summary["sections"][name] = {
            "section_name": f".ROM.{name}", "descriptor_offset": hex(expected["descriptor_offset"]),
            "file_offset": hex(offset), "compressed_bytes": packed_size,
            "compressed_sha256": sha256(packed), "source_flags": hex(flags),
            "linked_base": f"0x{destination:08x}", "linked_flags": hex(ram_flags),
            "expanded_bytes": expanded_size, "expanded_sha256": sha256(expanded),
            "declared_size_and_hash_verified": True,
        }
    return extracted, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--extract-dir", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    extracted, summary = extract_sections(args.main.read_bytes())
    if args.extract_dir:
        args.extract_dir.mkdir(parents=True, exist_ok=True)
        for name, data in extracted.items():
            target = args.extract_dir / f"{name}.payload"
            if target.exists():
                raise FileExistsError(f"Refusing to overwrite {target}")
            target.write_bytes(data)
            if sha256(target.read_bytes()) != SECTIONS[name]["expanded_sha256"]:
                raise OSError(f"Extraction readback failed for {name}")
    output = json.dumps(summary, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
