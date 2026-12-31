"""Build a V1.7-labelled B700 package for update-menu observation ONLY.

The six container headers advertise V1.7. Every firmware payload, including
the internal V1.6 build string, remains byte-identical to official V1.6.
DO NOT INSTALL this probe on a camera.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .container import decode, encode, records


STOCK_SHA256 = "668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6"
PROBE_SHA256 = "eabe8be687b190895f9cfa223669a6aee0e3df2ddf82d463f50945ac58ef9430"
OLD_VER, NEW_VER = b"VER=F598F-160", b"VER=F598F-170"
OLD_DVR, NEW_DVR = b"DVR=1.60", b"DVR=1.70"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_probe(stock: bytes) -> tuple[bytes, dict]:
    if len(stock) != 20_854_528 or sha256(stock) != STOCK_SHA256:
        raise ValueError("Input must be the exact official COOLPIX B700 V1.6 firmware.bin")
    plain = decode(stock)
    before, tail = records(plain)
    if encode(plain) != stock:
        raise AssertionError("Official round-trip mismatch")
    if before[0].payload.count(OLD_VER[len(b"VER="):]) != 1:
        raise AssertionError("Expected internal V1.6 build string not found")
    edited = bytearray(plain)
    cursor = 0
    for record in before:
        header = record.header
        if header.count(OLD_VER) != 1:
            raise AssertionError(f"Unexpected version field in {record.name}")
        if header.count(OLD_DVR) != (0 if record.name == "PTBL" else 1):
            raise AssertionError(f"Unexpected DVR field in {record.name}")
        replacement = header.replace(OLD_VER, NEW_VER).replace(OLD_DVR, NEW_DVR)
        if len(replacement) != len(header):
            raise AssertionError("Header length changed")
        edited[cursor : cursor + 256] = replacement
        cursor = record.end
    probe = encode(bytes(edited))
    after, new_tail = records(decode(probe))
    if len(probe) != len(stock) or new_tail != tail:
        raise AssertionError("Container framing changed")
    if any(a.payload != b.payload or a.declared_sum != b.declared_sum for a, b in zip(before, after)):
        raise AssertionError("A firmware payload or checksum changed")
    if sha256(probe) != PROBE_SHA256:
        raise AssertionError("Unexpected version-probe output")
    return probe, {
        "purpose": "update-menu observation only; DO NOT INSTALL",
        "input_sha256": STOCK_SHA256,
        "output_sha256": PROBE_SHA256,
        "output_bytes": len(probe),
        "changed_header_count": len(after),
        "payloads_identical_to_official_v16": True,
        "all_six_record_sums_valid": True,
        "internal_build_remains_v16": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True, help="Official Nikon B700 V1.6 firmware.bin")
    parser.add_argument("--output", type=Path, required=True, help="New local probe path")
    args = parser.parse_args()
    input_path = args.stock.resolve(strict=True)
    output_path = args.output.resolve()
    if output_path == input_path or output_path.exists():
        parser.error("Output must be new and distinct from input")
    probe, report = make_probe(input_path.read_bytes())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(probe)
    if sha256(output_path.read_bytes()) != PROBE_SHA256:
        output_path.unlink(missing_ok=True)
        raise OSError("Probe readback hash mismatch")
    output_path.with_suffix(".audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), **report}, indent=2))


if __name__ == "__main__":
    main()
