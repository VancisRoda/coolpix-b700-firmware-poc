"""B700 container transform and record checks.

The 16-byte transform was documented for COOLPIX P610 by the NativeDNG
research project. This implementation was written for the B700 POC.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


ORDER = (2, 0, 3, 1, 5, 7, 4, 6, 11, 10, 9, 8, 14, 12, 13, 15)
# The first header has no leading section token; "main" is our local label.
# The other labels are the literal tokens in this B700's section headers.
RECORD_NAMES = ("main", "NDATA", "IPL", "PTBL", "A9262", "VRM")
HEADER_BYTES = 256


@dataclass(frozen=True)
class Record:
    name: str
    header: bytes
    payload: bytes
    end: int
    declared_sum: int


def decode(image: bytes) -> bytes:
    """Undo byte substitution and within-block permutation."""
    if len(image) % 16:
        raise ValueError("Firmware length is not divisible by 16")
    result = bytearray(len(image))
    for start in range(0, len(image), 16):
        block = image[start : start + 16]
        for destination, source in enumerate(ORDER):
            result[start + destination] = (0xBB - block[source]) & 0xFF
    return bytes(result)


def encode(plain: bytes) -> bytes:
    """Reapply the inverse transform."""
    if len(plain) % 16:
        raise ValueError("Decoded length is not divisible by 16")
    result = bytearray(len(plain))
    for start in range(0, len(plain), 16):
        for destination, source in enumerate(ORDER):
            result[start + source] = (0xBB - plain[start + destination]) & 0xFF
    return bytes(result)


def records(plain: bytes) -> tuple[list[Record], bytes]:
    """Parse all six records and validate each declared byte sum."""
    cursor = 0
    found: list[Record] = []
    for name in RECORD_NAMES:
        header = plain[cursor : cursor + HEADER_BYTES]
        if len(header) != HEADER_BYTES:
            raise ValueError(f"Truncated header: {name}")
        first_line = header.split(b"\r\n", 1)[0]
        prefix = b"LENGTH=" if name == "main" else name.encode("ascii") + b" LENGTH="
        if not first_line.startswith(prefix):
            raise ValueError(f"Unexpected record identity at {name}")
        match = re.search(rb"LENGTH=(\d+).* SUM=(\d+)", first_line)
        if match is None:
            raise ValueError(f"Invalid header: {name}")
        length, declared_sum = (int(number) for number in match.groups())
        payload_start = cursor + HEADER_BYTES
        end = payload_start + length
        if end > len(plain):
            raise ValueError(f"Truncated payload: {name}")
        payload = plain[payload_start:end]
        if sum(payload) & 0xFFFFFFFF != declared_sum:
            raise ValueError(f"SUM mismatch: {name}")
        found.append(Record(name, header, payload, end, declared_sum))
        cursor = end
    return found, plain[cursor:]


def replace_main(plain: bytes, new_payload: bytes) -> bytes:
    """Replace only main.payload, preserving framing and all later records."""
    parsed, _ = records(plain)
    main = parsed[0]
    if len(new_payload) != len(main.payload):
        raise ValueError("Main payload length changed")
    match = re.search(rb"SUM=(\d+)", main.header)
    if match is None:
        raise ValueError("No SUM field in main header")
    new_sum = str(sum(new_payload) & 0xFFFFFFFF).encode("ascii")
    if len(new_sum) != len(match.group(1)):
        raise ValueError("SUM width changed")
    header = main.header[: match.start(1)] + new_sum + main.header[match.end(1) :]
    return header + new_payload + plain[main.end :]
