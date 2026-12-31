"""Inspect a locally supplied B700 V1.6 stock or exact POC container.

Decoded firmware is written only when --extract-main is explicitly supplied.
The extracted file is Nikon-derived material; keep it private.
"""

import argparse
import json
import struct
from pathlib import Path

from .build import STOCK_SHA256, sha256
from .container import decode, records


POC_SHA256 = "e624eedc951b9b6664cbd385349aad4f5fdf13be8333ee0e952c0ebabb82f9ef"
STOCK_VALUES = (2000, 1666, 1333, 1000, 666, 333, 0, -333, -666, -1000, -1333, -1666, -2000)
POC_VALUES = (2333, *STOCK_VALUES[1:-1], -2333)


def all_offsets(haystack: bytes, needle: bytes) -> list[str]:
    result = []
    cursor = 0
    while True:
        position = haystack.find(needle, cursor)
        if position < 0:
            return result
        result.append(f"0x{position:x}")
        cursor = position + 1


def inspect(data: bytes) -> tuple[dict, bytes]:
    digest = sha256(data)
    if digest not in (STOCK_SHA256, POC_SHA256):
        raise ValueError("File is neither audited official V1.6 nor the exact POC candidate")
    parsed, tail = records(decode(data))
    main = parsed[0].payload
    report = {
        "identity": "official-v1.6" if digest == STOCK_SHA256 else "exact-poc-v1.6",
        "sha256": digest,
        "encoded_bytes": len(data),
        "records": [{"name": r.name, "payload_bytes": len(r.payload), "declared_sum": r.declared_sum}
                    for r in parsed],
        "trailing_bytes": len(tail),
        "exposure_table_offsets_stock_values": all_offsets(main, struct.pack("<13i", *STOCK_VALUES)),
        "exposure_table_offsets_poc_values": all_offsets(main, struct.pack("<13i", *POC_VALUES)),
    }
    return report, main


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", type=Path, required=True)
    parser.add_argument("--extract-main", type=Path, help="Private path for Nikon-derived main.payload")
    args = parser.parse_args()
    report, payload = inspect(args.firmware.read_bytes())
    if args.extract_main:
        destination = args.extract_main.resolve()
        if destination.exists():
            parser.error("Extraction destination already exists")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        report["main_extracted"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
