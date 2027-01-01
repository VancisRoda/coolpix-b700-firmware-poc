"""Bounded append-only allocations in the exact B700 V1.6 linked layout.

The caller supplies all firmware bytes and already composed logical runtime
data. This helper preserves those bytes, appends original feature content at
stock section ends and owns only the corresponding length fields. A data
extension still requires the caller to recompress its original source slot.
"""

from __future__ import annotations

import hashlib
import struct


_MODEL = {
    "main_base": 0x000C0000,
    "rom_bias": 0x10000000,
    "secinfo_offset": 0x1000,
    "secinfo_bytes": 0x610,
    "secinfo_sha256": "3e791874e8d7627b0846e7702b9f8231913afc47477c31d1cb7b99b6d482b870",
    "descriptor_count": 44,
    "text": {"name": ".text", "rom_name": ".ROM.text", "next_name": ".rodata",
             "linked_base": 0x000C1800, "bytes": 0x63F39C, "flags": 0x21, "rom_flags": 0x21},
    "data": {"name": ".data", "rom_name": ".ROM.data", "next_name": ".prog",
             "linked_base": 0xC0CEB800, "bytes": 0x3E5C44, "flags": 0x2A, "rom_flags": 0x2},
    "prog_bytes": 0xF700,
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _records(main: bytes) -> dict[str, dict]:
    model = _MODEL
    first = model["secinfo_offset"]
    end = first + model["secinfo_bytes"]
    if not 0 <= first < end <= len(main):
        raise ValueError("Section metadata is outside main.payload")
    if _sha(main[first:end]) != model["secinfo_sha256"]:
        raise ValueError("Section metadata differs from the original audited layout")
    base = model["main_base"]
    pointer = base + first
    seen = set()
    result = {}
    while pointer:
        offset = pointer - base
        if pointer in seen or offset & 3 or not first <= offset <= end - 24:
            raise ValueError("Invalid or cyclic section-descriptor link")
        seen.add(pointer)
        next_pointer, name_pointer, address, size, flags, link = struct.unpack_from("<6I", main, offset)
        name_offset = name_pointer - base
        if not first <= name_offset < end:
            raise ValueError("Section name is outside the metadata block")
        terminator = main.find(b"\0", name_offset, min(end, name_offset + 64))
        if terminator < 0:
            raise ValueError("Unbounded section name")
        try:
            name = main[name_offset:terminator].decode("ascii")
        except UnicodeError as error:
            raise ValueError("Non-ASCII section name") from error
        if not name.startswith(".") or name in result:
            raise ValueError("Invalid or duplicate section name")
        result[name] = {"offset": offset, "pointer": pointer, "next": next_pointer,
                        "name": name, "address": address, "bytes": size,
                        "flags": flags, "link": link}
        pointer = next_pointer
    if len(result) != model["descriptor_count"]:
        raise ValueError("Unexpected number of section descriptors")
    for record in result.values():
        if record["link"] and record["link"] not in seen:
            raise ValueError("Linked section target is not a descriptor")
        if record["name"].startswith(".ROM."):
            target = result.get("." + record["name"][5:])
            if target is None or record["link"] != target["pointer"]:
                raise ValueError("ROM section does not link to its matching RAM section")
            source = record["address"] - model["rom_bias"] - base
            if source < 0 or source + record["bytes"] > len(main):
                raise ValueError("ROM section source is outside main.payload")
    info = result.get(".secinfo")
    if info is None or (info["address"], info["bytes"]) != (base + first, end - first):
        raise ValueError("Native metadata descriptor does not describe its own block")
    return result


def _geometry(main: bytes, records: dict[str, dict], name: str) -> dict:
    expected = _MODEL[name]
    ram = records.get(expected["name"])
    rom = records.get(expected["rom_name"])
    if ram is None or rom is None:
        raise ValueError("Required append section is absent")
    if (ram["address"], ram["bytes"], ram["flags"], rom["flags"]) != (
            expected["linked_base"], expected["bytes"], expected["flags"], expected["rom_flags"]):
        raise ValueError("Append section geometry differs from the original layout")
    end = ram["address"] + ram["bytes"]
    higher = [record for record in records.values()
              if not record["name"].startswith(".ROM.") and record["address"] >= end
              and record["name"] != ram["name"]]
    if not higher:
        raise ValueError("No fixed upper allocation bounds the append section")
    successor = min(higher, key=lambda record: record["address"])
    if successor["name"] != expected["next_name"]:
        raise ValueError("Unexpected next linked section")
    capacity = successor["address"] - end
    result = {"ram": ram, "rom": rom, "original_end": end,
              "successor": successor, "capacity": capacity}
    if name == "text":
        if rom["bytes"] != ram["bytes"]:
            raise ValueError("Text ROM and linked lengths disagree")
        source = rom["address"] - _MODEL["rom_bias"] - _MODEL["main_base"]
        later = [record for record in records.values()
                 if record["name"].startswith(".ROM.") and record["address"] >= rom["address"] + rom["bytes"]
                 and record["name"] != rom["name"]]
        if not later:
            raise ValueError("No next ROM section bounds text")
        next_rom = min(later, key=lambda record: record["address"])
        if next_rom["name"] != ".ROM" + expected["next_name"]:
            raise ValueError("Unexpected ROM section after text")
        next_source = next_rom["address"] - _MODEL["rom_bias"] - _MODEL["main_base"]
        source_end = source + ram["bytes"]
        capacity = min(capacity, next_source - source_end)
        if not 0 <= source_end <= next_source <= len(main) or capacity < 0:
            raise ValueError("Invalid text source allocation")
        result.update({"source": source, "source_end": source_end,
                       "next_source": next_source, "capacity": capacity})
    if capacity < 0:
        raise ValueError("Append section already overlaps its fixed successor")
    return result


def _unchanged_outside(before: bytes, after: bytes, ranges: list[tuple[int, int]]) -> None:
    if len(before) != len(after):
        raise AssertionError("Main payload length changed")
    cursor = 0
    for start, end in sorted(ranges):
        if not 0 <= start <= end <= len(before):
            raise AssertionError("Owned range outside main.payload")
        if before[cursor:start] != after[cursor:start]:
            raise AssertionError("Bytes outside builder-owned ranges changed")
        cursor = max(cursor, end)
    if before[cursor:] != after[cursor:]:
        raise AssertionError("Main tail outside builder-owned ranges changed")


def apply_extensions(main: bytes, expanded: dict[str, bytes], specs: list[dict]) -> tuple[bytes, dict, dict]:
    """Append into verified stock gaps; relative offsets start at stock ends.

    All allocations must be supplied in this one pass. Existing metadata must
    be stock, while ordinary code and logical resource edits are preserved.
    Text allocations require four-byte alignment. Data gaps are zero-filled.
    """
    records = _records(main)
    geometry = {name: _geometry(main, records, name) for name in ("text", "data")}
    if "data" not in expanded or "prog" not in expanded:
        raise ValueError("Both original runtime sections must be supplied")
    if len(expanded["data"]) != geometry["data"]["ram"]["bytes"] or len(expanded["prog"]) != _MODEL["prog_bytes"]:
        raise ValueError("Expanded input lengths differ from the original layout")
    plans = {name: {"writes": {}, "owners": {}, "allocations": []} for name in ("text", "data")}
    for spec in specs:
        if set(spec) != {"section", "relative_offset", "content", "owner"}:
            raise ValueError("Extension requires section, relative_offset, content and owner")
        name, offset, content, owner = (spec[key] for key in ("section", "relative_offset", "content", "owner"))
        if name not in plans:
            raise ValueError("Only text and data append sections are supported")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ValueError("Relative append offset must be a nonnegative integer")
        if not isinstance(content, bytes) or not content or not isinstance(owner, str) or not owner.strip():
            raise ValueError("Append content must be nonempty bytes and owner must be named")
        if name == "text" and (offset % 4 or len(content) % 4):
            raise ValueError("Text append content and relative offset must be four-byte aligned")
        if offset + len(content) > geometry[name]["capacity"]:
            raise ValueError("Append would overlap the next fixed section")
        plan = plans[name]
        for relative, value in enumerate(content, offset):
            if relative in plan["writes"] and plan["writes"][relative] != value:
                raise ValueError("Contradictory overlapping append allocations")
            plan["writes"][relative] = value
            plan["owners"].setdefault(relative, set()).add(owner)
        plan["allocations"].append({"owner": owner, "relative_offset": offset, "bytes": len(content),
                                     "linked_address": hex(geometry[name]["original_end"] + offset),
                                     "content_sha256": _sha(content)})
    result = bytearray(main)
    new_expanded = dict(expanded)
    allowed = []
    summaries = {}
    modified_runtime = []
    for name, plan in plans.items():
        if not plan["writes"]:
            continue
        shape = geometry[name]
        growth = max(plan["writes"]) + 1
        appended = bytearray(growth)
        for offset, value in plan["writes"].items():
            appended[offset] = value
        old_length = shape["ram"]["bytes"]
        new_length = old_length + growth
        ram_length_field = shape["ram"]["offset"] + 12
        struct.pack_into("<I", result, ram_length_field, new_length)
        allowed.append((ram_length_field, ram_length_field + 4))
        summary = {"original_linked_end": hex(shape["original_end"]),
                   "new_linked_end": hex(shape["original_end"] + growth),
                   "original_bytes": old_length, "expanded_bytes": new_length,
                   "appended_region_bytes": growth, "next_fixed_section": shape["successor"]["name"],
                   "next_fixed_address": hex(shape["successor"]["address"]),
                   "remaining_gap_bytes": shape["capacity"] - growth,
                   "unallocated_gap_bytes_zero_filled": growth - len(plan["writes"]),
                   "identical_shared_byte_count": sum(len(owners) > 1 for owners in plan["owners"].values()),
                   "allocations": plan["allocations"]}
        if name == "text":
            lo, hi = shape["source_end"], shape["next_source"]
            if any(main[lo:hi]):
                raise ValueError("Original text padding is not entirely zero")
            result[lo:lo + growth] = appended
            allowed.append((lo, lo + growth))
            rom_length_field = shape["rom"]["offset"] + 12
            struct.pack_into("<I", result, rom_length_field, new_length)
            allowed.append((rom_length_field, rom_length_field + 4))
            before_end = (shape["source_end"] + 511) // 512 * 512
            after_end = (shape["source_end"] + growth + 511) // 512 * 512
            if after_end > shape["next_source"]:
                raise ValueError("Rounded text sector read would overlap the next section")
            summary["nand"] = {"sector_bytes": 512,
                               "source_transfer_unit_bytes": 512,
                               "transfer_unit_evidence": "IPL0x3444..0x3454 computes (ROM length+511)>>9",
                               "physical_nand_page_geometry_verified": False,
                               "rounded_source_end_before": hex(before_end),
                               "rounded_source_end_after": hex(after_end),
                               "added_sector_count": (after_end - before_end) // 512,
                               "added_source_transfer_units": (after_end - before_end) // 512,
                               "rounded_read_within_fixed_next_source": True}
        else:
            new_expanded[name] = expanded[name] + bytes(appended)
            modified_runtime.append(name)
            summary["compressed_length_update_deferred_to_repacker"] = True
            summary["old_logical_prefix_preserved"] = new_expanded[name][:old_length] == expanded[name]
        summaries[name] = summary
    output = bytes(result)
    _unchanged_outside(main, output, allowed)
    for name in expanded:
        if name not in modified_runtime and new_expanded[name] != expanded[name]:
            raise AssertionError("An unallocated runtime section changed")
    report = {"scope": "typed append-only allocation in original fixed layout; data repack still required",
              "section_descriptors_verified": len(records),
              "baseline_secinfo_sha256": _MODEL["secinfo_sha256"],
              "allowed_main_ranges": sorted(allowed),
              "modified_runtime_sections": modified_runtime,
              "expanded_lengths": {name: len(data) for name, data in new_expanded.items()},
              "extensions": summaries, "main_length_unchanged": True,
              "outside_owned_main_ranges_preserved": True,
              "all_unallocated_runtime_sections_preserved": True,
              "hardware_boot_verified": False}
    return output, new_expanded, report
