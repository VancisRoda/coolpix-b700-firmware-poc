"""Build a pinned B700 V1.6 patch variant from exact official input.

No firmware is downloaded or bundled. No USB or SD operations are performed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .container import decode, encode, records, replace_main


STOCK_SHA256 = "668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6"
STOCK_BYTES = 20_854_528
PATCH_FILE = Path(__file__).resolve().parents[1] / "patches" / "exposure_descriptor_2333_v16.json"
VARIANTS = {
    "descriptor": PATCH_FILE,
    "menu-label": PATCH_FILE.parent / "menu_label_poc_v16.json",
    "ptp-remap": PATCH_FILE.parent / "exposure_ptp_remap_1666_to_2000_v16.json",
    "ptp-code23": PATCH_FILE.parent / "exposure_ptp_code23_v16.json",
    "menu-code23": PATCH_FILE.parent / "exposure_menu_code23_v16.json",
    "integrated-code23": PATCH_FILE.parent / "exposure_integrated_code23_v16.json",
    "integrated-code23-v2": PATCH_FILE.parent / "exposure_integrated_code23_v2_v16.json",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_candidate(stock: bytes, patch_file: Path = PATCH_FILE) -> tuple[bytes, dict]:
    """Patch only an exact official V1.6 image, then audit every changed span."""
    if len(stock) != STOCK_BYTES or sha256(stock) != STOCK_SHA256:
        raise ValueError("Input is not the audited official COOLPIX B700 V1.6 firmware.bin")
    source = decode(stock)
    before, original_tail = records(source)
    if encode(source) != stock:
        raise AssertionError("Official container round-trip failed")
    journal = json.loads(patch_file.read_text(encoding="utf-8"))
    entries = journal["patches"]
    main = bytearray(before[0].payload)
    covered: set[int] = set()
    changed: set[int] = set()
    for item in entries:
        offset = int(item["offset"], 0)
        expected = bytes.fromhex(item["expected"])
        replacement = bytes.fromhex(item["replacement"])
        if not expected or len(expected) != len(replacement):
            raise ValueError("Patch spans must be nonempty and equal length")
        if offset < 0 or offset + len(expected) > len(main):
            raise ValueError(f"Patch span outside main.payload: {offset:#x}")
        span = set(range(offset, offset + len(expected)))
        if covered & span:
            raise ValueError(f"Overlapping patch span: {offset:#x}")
        if main[offset : offset + len(expected)] != expected:
            raise ValueError(f"Unexpected bytes at {offset:#x}")
        covered.update(span)
        changed.update(offset + i for i, (a, b) in enumerate(zip(expected, replacement)) if a != b)
        main[offset : offset + len(expected)] = replacement
    patched_plain = replace_main(source, bytes(main))
    candidate = encode(patched_plain)
    after, candidate_tail = records(decode(candidate))
    if len(candidate) != len(stock) or candidate_tail != original_tail:
        raise AssertionError("Container framing or tail changed")
    if any(a.header != b.header or a.payload != b.payload for a, b in zip(before[1:], after[1:])):
        raise AssertionError("A non-main record changed")
    actual = {i for i, (a, b) in enumerate(zip(before[0].payload, after[0].payload)) if a != b}
    if actual != changed or after[0].payload != bytes(main):
        raise AssertionError("Unexpected main payload differences")
    if sha256(candidate) != journal["expected_output_sha256"]:
        raise AssertionError("Candidate hash differs from the pinned variant hash")
    report = {
        "input_sha256": sha256(stock),
        "output_sha256": sha256(candidate),
        "output_bytes": len(candidate),
        "changed_main_payload_bytes": len(changed),
        "changed_main_payload_offsets": [f"0x{i:x}" for i in sorted(changed)],
        "main_sum_before": before[0].declared_sum,
        "main_sum_after": after[0].declared_sum,
        "six_record_sums_valid": True,
        "other_five_records_identical": True,
        "firmware_repack_roundtrip": encode(decode(candidate)) == candidate,
    }
    return candidate, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True, help="Nikon's official B700 V1.6 firmware.bin")
    parser.add_argument("--output", type=Path, required=True, help="Output firmware.bin outside this repository")
    parser.add_argument("--variant", choices=VARIANTS, default="descriptor",
                        help="Patch variant; descriptor and ptp-remap were installed on one camera")
    parser.add_argument("--experimental", action="store_true",
                        help="Required to build a nondefault variant")
    args = parser.parse_args()
    if args.variant != "descriptor" and not args.experimental:
        parser.error("Nondefault variants require --experimental")
    stock_path = args.stock.resolve(strict=True)
    output = args.output.resolve()
    if stock_path == output or output.exists():
        parser.error("Output must be a new path, distinct from the official input")
    candidate, report = make_candidate(stock_path.read_bytes(), VARIANTS[args.variant])
    report["variant"] = args.variant
    report["prior_physical_test_on_one_camera"] = args.variant in ("descriptor", "ptp-remap")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(candidate)
    if sha256(output.read_bytes()) != report["output_sha256"]:
        output.unlink(missing_ok=True)
        raise OSError("Output read-back hash mismatch")
    report_path = output.with_suffix(".audit.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "audit": str(report_path), **report}, indent=2))


if __name__ == "__main__":
    main()
