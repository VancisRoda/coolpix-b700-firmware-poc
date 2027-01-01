"""Compose byte journals in initialized RAM, then repack their original slots.

Logical RAM edits remain small source journals. The caller supplies every byte
of the original firmware; no packed or unpacked Nikon resource is bundled.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

from analysis.lzss_repack_lab import compress_lzss
from analysis.runtime_sections import SECTIONS, decompress_lzss, extract_sections
from .build import STOCK_BYTES, STOCK_SHA256, sha256
from .container import decode, encode, records, replace_main


def validate_raw_main_edits(source: bytes, raw: dict[int, int]) -> None:
    """Reserve section layout and compressed streams for typed builder updates."""
    # Reserve every runtime source slot and both descriptor records, including
    # sections not repacked by this selection. Only this builder changes lengths.
    # The native .secinfo descriptor declares this complete 0x610-byte block,
    # containing44 section records and names, including text, BSS and stacks.
    protected_ranges = [(0x1000, 0x1610)]
    for section in SECTIONS.values():
        rom = section["descriptor_offset"]
        ram = struct.unpack_from("<I", source, rom + 20)[0] - 0x000C0000
        if not 0 <= ram <= len(source) - 24:
            raise ValueError("Linked runtime descriptor is outside main.payload")
        protected_ranges.extend(((rom, rom + 24), (ram, ram + 24),
                                 (section["file_offset"], section["file_offset"] + section["compressed_bytes"])))
    if any(start <= offset < end for offset in raw for start, end in protected_ranges):
        raise ValueError("Raw main edit touches a reserved runtime slot or layout descriptor")


def rebuild_main(source: bytes, expanded: dict[str, bytes], writes: dict[str, dict[int, int]],
                 extensions: list[dict] | None = None) -> tuple[bytes, dict]:
    """Repack only edited RAM sections and retain every other original byte."""
    result = bytearray(source)
    raw = writes.get("main", {})
    validate_raw_main_edits(source, raw)
    allowed = set(raw)
    for offset, value in raw.items():
        if not 0 <= offset < len(source):
            raise ValueError("Raw main edit is outside the image")
        result[offset] = value
    targets = {name: bytearray(data) for name, data in expanded.items()}
    runtime_domains = set()
    for domain, changes in writes.items():
        if domain == "main":
            continue
        if not domain.startswith("runtime.") or domain[8:] not in SECTIONS:
            raise ValueError(f"Unknown patch domain: {domain}")
        name = domain[8:]
        for offset, value in changes.items():
            if not 0 <= offset < len(targets[name]):
                raise ValueError("RAM edit is outside its original expanded section")
            targets[name][offset] = value
        runtime_domains.add(domain)
    layout_report = None
    if extensions:
        from .layout_extensions import apply_extensions
        extended_main, extended_data, layout_report = apply_extensions(
            bytes(result), {name: bytes(value) for name, value in targets.items()}, extensions)
        result = bytearray(extended_main)
        targets = {name: bytearray(value) for name, value in extended_data.items()}
        for start, end in layout_report["allowed_main_ranges"]:
            allowed.update(range(start, end))
        runtime_domains.update("runtime." + name for name in layout_report["modified_runtime_sections"])
    report = {}
    for domain in sorted(runtime_domains):
        changes = writes.get(domain, {})
        name = domain[8:]
        section = SECTIONS[name]
        start, original_size = section["file_offset"], section["compressed_bytes"]
        size_field = section["descriptor_offset"] + 12
        reserved = set(range(start, start + original_size)) | set(range(size_field, size_field + 4))
        if reserved & set(raw):
            raise ValueError("Raw and RAM edits conflict with a repacked section or its length field")
        target = targets[name]
        packed = compress_lzss(bytes(target))
        if len(packed) > original_size:
            raise ValueError(f"Repacked {name} would exceed its original compressed allocation")
        if decompress_lzss(packed, len(target)) != bytes(target):
            raise AssertionError("RAM section round-trip mismatch")
        result[start:start + len(packed)] = packed
        struct.pack_into("<I", result, size_field, len(packed))
        allowed.update(range(start, start + len(packed)))
        allowed.update(range(size_field, size_field + 4))
        report[domain] = {"logical_changed_bytes": len(changes),
                          "expanded_output_bytes": len(target),
                          "expanded_size_unchanged": len(target) == len(expanded[name]),
                          "expanded_output_sha256": sha256(target),
                          "source_compressed_bytes": original_size,
                          "repacked_bytes": len(packed),
                          "fits_original_compressed_allocation": True,
                          "expanded_roundtrip_matches_all_intended_bytes": True,
                          "unused_source_slot_tail_preserved": True}
    if layout_report is not None:
        report["layout_extensions"] = layout_report
    actual = {index for index, (old, new) in enumerate(zip(source, result)) if old != new}
    if len(result) != len(source) or not actual <= allowed:
        raise AssertionError("Repacker changed bytes outside its declared ranges")
    return bytes(result), report


def materialize_journal(targets: dict[str, bytes], journal: dict, owner: str) -> tuple[dict, dict, list]:
    """Resolve a small source IR without reading any external file or asset."""
    from .modpack import journal_contract, journal_writes

    for field, domain_name in (("input_main_sha256", "main"),
                               ("input_runtime_data_sha256", "runtime.data")):
        if field in journal and journal[field] != sha256(targets[domain_name]):
            raise ValueError(f"Journal input scope does not match {domain_name}")

    domain = journal.get("domain", "main")
    if domain == "multi":
        components = journal.get("components", [])
        if not isinstance(components, list):
            raise ValueError("Multi-domain journal components must be a list")
    else:
        components = [journal]
    changes, contracts = {}, {}
    for component in components:
        target = component.get("domain", "main")
        if target not in targets or target in changes:
            raise ValueError("Journal has an unknown or duplicate component domain")
        if target != "main" and component.get("input_sha256", journal.get("input_sha256")) != sha256(targets[target]):
            raise ValueError("Runtime journal input does not match the expanded section")
        changes[target] = journal_writes(targets[target], component["patches"])
        contracts[target] = journal_contract(targets[target], component["patches"])
    extensions = []
    for spec in journal.get("extensions", []):
        if spec.get("section") not in ("text", "data"):
            raise ValueError("Unsupported extension section")
        if ("content_hex" in spec) == ("fragments" in spec):
            raise ValueError("Extension requires exactly one content representation")
        if "content_hex" in spec:
            content = bytes.fromhex(spec["content_hex"])
        else:
            parts = []
            for fragment in spec["fragments"]:
                if set(fragment) == {"hex"}:
                    parts.append(bytes.fromhex(fragment["hex"]))
                elif set(fragment) == {"source_domain", "offset", "length"}:
                    source = targets.get(fragment["source_domain"])
                    offset = int(fragment["offset"], 0) if isinstance(fragment["offset"], str) else fragment["offset"]
                    length = fragment["length"]
                    if (source is None or not isinstance(offset, int) or isinstance(offset, bool)
                            or not isinstance(length, int) or isinstance(length, bool)
                            or offset < 0 or length <= 0 or offset + length > len(source)):
                        raise ValueError("Extension copy exceeds its original source domain")
                    parts.append(source[offset:offset + length])
                else:
                    raise ValueError("Unsupported extension fragment")
            content = b"".join(parts)
        offset = spec.get("relative_offset", 0)
        offset = int(offset, 0) if isinstance(offset, str) else offset
        extensions.append({"section": spec["section"], "relative_offset": offset,
                           "content": content, "owner": owner})
    if not changes and not extensions:
        raise ValueError("Journal has no edits or allocations")
    return changes, contracts, extensions


def compose_runtime(stock: bytes, catalog: dict, requested: list[str], *, root: Path,
                    expected_sha256: str | None = None) -> tuple[bytes, dict]:
    # Import only when called, after modpack's public helpers are initialized.
    from .modpack import merge_writes, resolve_features

    if len(stock) != STOCK_BYTES or sha256(stock) != STOCK_SHA256:
        raise ValueError("Input is not exact official B700 V1.6")
    selected = resolve_features(catalog, requested)
    plain = decode(stock)
    before, tail = records(plain)
    if encode(plain) != stock:
        raise AssertionError("Official container round trip failed")
    source = before[0].payload
    expanded, expansion_report = extract_sections(source)
    targets = {"main": source, **{f"runtime.{key}": value for key, value in expanded.items()}}
    by_domain: dict[str, dict[str, dict[int, int]]] = {}
    contracts_by_domain: dict[str, dict[str, dict[int, int]]] = {}
    feature_reports = []
    all_extensions = []
    for name in selected:
        feature = catalog["features"][name]
        path = (root / feature["journal"]).resolve(strict=True)
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Journal path escapes the repository")
        journal = json.loads(path.read_text(encoding="utf-8"))
        domain = journal.get("domain", "main")
        if domain != feature.get("domain", "main"):
            raise ValueError("Feature and journal domains do not match")
        if domain not in targets and domain != "multi":
            raise ValueError(f"Unknown journal domain: {domain}")
        changes, contracts, extensions = materialize_journal(targets, journal, name)
        for target, contract in contracts.items():
            contracts_by_domain.setdefault(target, {})[name] = contract
        single_main, _ = rebuild_main(source, expanded, changes, extensions=extensions)
        single_sha = sha256(encode(replace_main(plain, single_main)))
        if single_sha != journal["expected_output_sha256"]:
            raise ValueError(f"Independent pinned output mismatch for {name}")
        for target, target_writes in changes.items():
            by_domain.setdefault(target, {})[name] = target_writes
        all_extensions.extend(extensions)
        from .modpack import journal_json_sha256
        feature_reports.append({"id": name, "domain": domain,
                                "journal": feature["journal"], "journal_sha256": sha256(path.read_bytes()),
                                "journal_json_sha256": journal_json_sha256(journal),
                                "independent_output_sha256": single_sha,
                                "logical_changed_bytes": sum(len(values) for values in changes.values()),
                                "appended_content_bytes": sum(len(spec["content"]) for spec in extensions),
                                "evidence_level": feature["evidence_level"],
                                "effect": feature["effect"], "preparation": feature.get("preparation")})
    merged = {}
    shared = {}
    for domain, changes in by_domain.items():
        merge_writes(contracts_by_domain[domain])
        merged[domain], owners = merge_writes(changes)
        shared[domain] = {hex(offset): names for offset, names in owners.items() if len(names) > 1}
    main, repack_report = rebuild_main(source, expanded, merged, extensions=all_extensions)
    candidate = encode(replace_main(plain, main))
    after, after_tail = records(decode(candidate))
    if len(candidate) != len(stock) or after_tail != tail or after[0].payload != main:
        raise AssertionError("Combined runtime candidate framing or payload mismatch")
    if any(a.header != b.header or a.payload != b.payload for a, b in zip(before[1:], after[1:])):
        raise AssertionError("A non-main record changed")
    digest = sha256(candidate)
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError("Combined runtime output does not match its pinned profile")
    report = {"scope": "offline logical RAM composition, fixed-slot repack and container audit; no hardware test",
              "catalog_content_sha256": sha256(json.dumps(catalog, sort_keys=True).encode("utf-8")),
              "input_sha256": STOCK_SHA256, "output_sha256": digest,
              "output_bytes": len(candidate), "features": feature_reports,
              "logical_changes_by_domain": {domain: len(changes) for domain, changes in merged.items()},
              "changed_main_payload_bytes": sum(a != b for a, b in zip(source, main)),
              "runtime_expansion": expansion_report, "runtime_repacking": repack_report,
              "shared_logical_edits": shared, "six_record_sums_valid": True,
              "other_five_records_identical": True,
              "firmware_repack_roundtrip": encode(decode(candidate)) == candidate,
              "profile_hash_verified": expected_sha256 is not None,
              "combined_image_hardware_tested": False}
    return candidate, report
