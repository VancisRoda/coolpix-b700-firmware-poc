"""Compose audited, source-only feature journals from exact official B700 V1.6.

This command builds local experimental images. It never connects to a camera.
Individual feature observations do not establish the behavior of a combination.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .build import STOCK_BYTES, STOCK_SHA256, sha256
from .container import decode, encode, records, replace_main


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "mods" / "catalog.json"


def journal_json_sha256(journal: dict) -> str:
    """Portable JSON identity, independent of file line endings and key order."""
    canonical = json.dumps(journal, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8"))


def load_catalog(path: Path = CATALOG) -> dict:
    catalog = json.loads(path.read_text(encoding="utf-8"))
    if (catalog.get("format_version") != 1
            or catalog.get("stock_sha256") != STOCK_SHA256):
        raise ValueError("Unsupported feature catalog or stock image")
    return catalog


def resolve_features(catalog: dict, requested: list[str]) -> list[str]:
    """Resolve dependencies and reject semantic conflicts before touching an image."""
    if not requested or len(requested) != len(set(requested)):
        raise ValueError("Select one or more distinct features")
    features = catalog["features"]
    selected: set[str] = set()
    visiting: set[str] = set()

    def visit(name: str) -> None:
        if name not in features:
            raise ValueError(f"Unknown feature: {name}")
        if name in visiting:
            raise ValueError(f"Feature dependency cycle: {name}")
        if name in selected:
            return
        visiting.add(name)
        for required in features[name].get("requires", []):
            visit(required)
        visiting.remove(name)
        selected.add(name)

    for name in requested:
        visit(name)
    for name in sorted(selected):
        incompatible = set(features[name].get("conflicts", [])) & selected
        if incompatible:
            raise ValueError(f"Incompatible features: {name}, {', '.join(sorted(incompatible))}")
    return sorted(selected)


def journal_writes(main: bytes, entries: list[dict]) -> dict[int, int]:
    """Validate a complete journal against stock, returning actual changed bytes."""
    covered: set[int] = set()
    writes: dict[int, int] = {}
    for entry in entries:
        offset = int(entry["offset"], 0)
        expected = bytes.fromhex(entry["expected"])
        replacement = bytes.fromhex(entry["replacement"])
        if not expected or len(expected) != len(replacement):
            raise ValueError("Journal spans must be nonempty and equal length")
        if offset < 0 or offset + len(expected) > len(main):
            raise ValueError(f"Journal span is outside main.payload: {offset:#x}")
        span = set(range(offset, offset + len(expected)))
        if span & covered:
            raise ValueError(f"Overlapping spans within a journal: {offset:#x}")
        if main[offset:offset + len(expected)] != expected:
            raise ValueError(f"Journal expected bytes do not match stock at {offset:#x}")
        covered.update(span)
        for index, (old, new) in enumerate(zip(expected, replacement)):
            if old != new:
                writes[offset + index] = new
    if not writes:
        raise ValueError("Journal does not change any payload byte")
    return writes


def journal_contract(main: bytes, entries: list[dict]) -> dict[int, int]:
    """Retain the entire desired span, including bytes a feature keeps stock.

    Two patches changing different bytes of the same instruction cannot silently
    create an unreviewed third instruction. Only identical overlap is accepted.
    """
    journal_writes(main, entries)  # Validate identity, bounds and span shape.
    desired = {}
    for entry in entries:
        start = int(entry["offset"], 0)
        desired.update((start + index, value)
                       for index, value in enumerate(bytes.fromhex(entry["replacement"])))
    return desired


def merge_writes(feature_writes: dict[str, dict[int, int]]) -> tuple[dict[int, int], dict[int, list[str]]]:
    """Allow identical shared edits; reject any contradictory byte replacement."""
    merged: dict[int, int] = {}
    owners: dict[int, list[str]] = {}
    for name in sorted(feature_writes):
        for offset, value in sorted(feature_writes[name].items()):
            if offset in merged and merged[offset] != value:
                raise ValueError(f"Contradictory byte at {offset:#x}: {owners[offset]} and {name}")
            merged[offset] = value
            owners.setdefault(offset, []).append(name)
    return merged, owners


def compose(stock: bytes, catalog: dict, requested: list[str], *, root: Path = ROOT,
            expected_sha256: str | None = None) -> tuple[bytes, dict]:
    if len(stock) != STOCK_BYTES or sha256(stock) != STOCK_SHA256:
        raise ValueError("Input is not the exact audited official B700 V1.6 firmware.bin")
    selected = resolve_features(catalog, requested)
    if any(catalog["features"][name].get("domain", "main") != "main" for name in selected):
        from .runtime_mods import compose_runtime
        return compose_runtime(stock, catalog, selected, root=root, expected_sha256=expected_sha256)
    plain = decode(stock)
    before, tail = records(plain)
    if encode(plain) != stock:
        raise AssertionError("Official image round trip failed")
    original = before[0].payload
    all_writes: dict[str, dict[int, int]] = {}
    all_contracts: dict[str, dict[int, int]] = {}
    feature_reports = []
    for name in selected:
        feature = catalog["features"][name]
        journal_path = (root / feature["journal"]).resolve(strict=True)
        if not journal_path.is_relative_to(root.resolve()):
            raise ValueError("Journal path escapes the repository")
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        writes = journal_writes(original, journal["patches"])
        if journal.get("domain", "main") != "main":
            raise ValueError("Runtime journals require an explicitly matching feature domain")
        all_contracts[name] = journal_contract(original, journal["patches"])
        solo_main = bytearray(original)
        for offset, value in writes.items():
            solo_main[offset] = value
        solo_sha = sha256(encode(replace_main(plain, bytes(solo_main))))
        if solo_sha != journal["expected_output_sha256"]:
            raise ValueError(f"Independent pinned output mismatch for {name}")
        all_writes[name] = writes
        feature_reports.append({"id": name, "journal": feature["journal"],
                                "journal_sha256": sha256(journal_path.read_bytes()),
                                "journal_json_sha256": journal_json_sha256(journal),
                                "independent_output_sha256": solo_sha,
                                "independent_changed_bytes": len(writes),
                                "evidence_level": feature["evidence_level"],
                                "effect": feature["effect"],
                                "preparation": feature.get("preparation")})
    merge_writes(all_contracts)
    writes, owners = merge_writes(all_writes)
    from .runtime_mods import validate_raw_main_edits
    validate_raw_main_edits(original, writes)
    main = bytearray(original)
    for offset, value in writes.items():
        main[offset] = value
    result = encode(replace_main(plain, bytes(main)))
    after, after_tail = records(decode(result))
    if len(result) != len(stock) or after_tail != tail:
        raise AssertionError("Container framing or tail changed")
    if any(a.header != b.header or a.payload != b.payload for a, b in zip(before[1:], after[1:])):
        raise AssertionError("Non-main record changed")
    differences = {i for i, (a, b) in enumerate(zip(original, after[0].payload)) if a != b}
    if differences != set(writes) or after[0].payload != bytes(main):
        raise AssertionError("Unexpected combined main.payload changes")
    digest = sha256(result)
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError("Combined output does not match the pinned profile hash")
    report = {"scope": "offline packaging and byte audit; combined image not tested on hardware",
              "catalog_content_sha256": sha256(json.dumps(catalog, sort_keys=True).encode("utf-8")),
              "input_sha256": STOCK_SHA256, "output_sha256": digest,
              "output_bytes": len(result), "features": feature_reports,
              "changed_main_payload_bytes": len(writes),
              "changed_main_payload_offsets": [f"0x{i:x}" for i in sorted(writes)],
              "shared_changed_bytes": {f"0x{i:x}": names for i, names in owners.items() if len(names) > 1},
              "six_record_sums_valid": True, "other_five_records_identical": True,
              "firmware_repack_roundtrip": encode(decode(result)) == result,
              "profile_hash_verified": expected_sha256 is not None,
              "combined_image_hardware_tested": False}
    return result, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Show feature catalog; no firmware needed")
    parser.add_argument("--stock", type=Path)
    parser.add_argument("--output", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--profile", help="Build a pinned incremental profile")
    choice.add_argument("--feature", action="append", help="Select feature; repeat for a custom combination")
    parser.add_argument("--experimental", action="store_true", help="Required for any build")
    args = parser.parse_args()
    catalog = load_catalog()
    if args.list:
        print(json.dumps(catalog, indent=2))
        return
    if not args.experimental or not args.stock or not args.output or not (args.profile or args.feature):
        parser.error("Build requires --stock, --output, --experimental and --profile or --feature")
    profile = catalog.get("profiles", {}).get(args.profile) if args.profile else None
    if args.profile and profile is None:
        parser.error("Unknown profile")
    stock_path = args.stock.resolve(strict=True)
    output = args.output.resolve()
    audit_path = output.with_suffix(".audit.json")
    if stock_path == output or output.exists() or audit_path.exists():
        parser.error("Output and audit paths must be new and distinct from the official input")
    requested = profile["features"] if profile else args.feature
    candidate, report = compose(stock_path.read_bytes(), catalog, requested,
                                expected_sha256=profile["output_sha256"] if profile else None)
    report["profile"] = args.profile
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(candidate)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    if sha256(output.read_bytes()) != report["output_sha256"]:
        raise OSError("Local output readback does not match; do not use this file")
    with audit_path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
