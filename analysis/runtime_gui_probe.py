"""Read actual Nikon language resources through their native ARM getter.

For a pinned candidate this expands the bytes actually packed in that image,
then maps its .data/.prog at their declared addresses. It does not draw a screen
or access a camera, and it does not substitute synthetic text for resources.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b700poc.container import decode, records
from b700poc.modpack import load_catalog, resolve_features
from runtime_sections import SECTIONS, decompress_lzss
from ptp_emulate import STACK, WORK_BASE, arm
from exposure_ui_ram_lab import TEXTS, index_handoff, widget_route
from exposure_symmetric23_lab import CODES
from exposure_halfstep30_lab import CODES as HALF_CODES, NEW_TEXTS as HALF_TEXTS
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP


LANGUAGE_BYTE = 0xC1D4BE48
RETURN = WORK_BASE + 0x4000
RESOURCES = {"firmware": 0x217, "auto_off_title": 0x20F, "auto_off_last": 0x256,
             "fn_button": 0x320, "peaking": 0x215, "bracketing": 0x42}


def expand_built_main(main: bytes, *, data_append_bytes: int = 0) -> dict[str, bytes]:
    """Read fixed source slots and an explicitly declared bounded data append.

    The profile hash must be checked by the caller first. The declared append
    is not inferred from an untrusted descriptor, and cannot cross .prog.
    """
    original_end = SECTIONS["data"]["linked_base"] + SECTIONS["data"]["expanded_bytes"]
    capacity = SECTIONS["prog"]["linked_base"] - original_end
    if (not isinstance(data_append_bytes, int) or isinstance(data_append_bytes, bool)
            or not 0 <= data_append_bytes <= capacity):
        raise ValueError("Declared data append exceeds its audited fixed successor")
    expanded = {}
    for name, section in SECTIONS.items():
        _next, _label, source, packed_size, _flags, link = struct.unpack_from(
            "<6I", main, section["descriptor_offset"])
        _next, _label, destination, size, _flags, _link = struct.unpack_from("<6I", main, link - 0xC0000)
        if source - 0x100C0000 != section["file_offset"] or destination != section["linked_base"]:
            raise ValueError("Built section mapping differs from the audited fixed layout")
        expected_size = section["expanded_bytes"] + (data_append_bytes if name == "data" else 0)
        if size != expected_size or not 0 < packed_size <= section["compressed_bytes"]:
            raise ValueError("Built runtime section does not fit its audited allocation")
        start = section["file_offset"]
        expanded[name] = decompress_lzss(main[start:start + packed_size], size)
    if hashlib.sha256(expanded["prog"]).hexdigest() != SECTIONS["prog"]["expanded_sha256"]:
        raise ValueError("This GUI probe expects the original runtime program")
    return expanded


class RuntimeGui:
    def __init__(self, main: bytes, expanded: dict[str, bytes]):
        self.uc = arm(main)
        self.data_bytes = len(expanded["data"])
        first = SECTIONS["data"]["linked_base"] & ~0xFFF
        last = (SECTIONS["prog"]["linked_base"] + len(expanded["prog"]) + 0xFFF) & ~0xFFF
        self.uc.mem_map(first, last - first)
        for name, data in expanded.items():
            self.uc.mem_write(SECTIONS[name]["linked_base"], data)

    def text(self, resource_id: int, language_index: int = 1) -> dict:
        if not 0 <= resource_id < 1976 or not 0 <= language_index < 37:
            raise ValueError("Resource or language index outside the reviewed table bounds")
        uc = self.uc
        uc.mem_write(LANGUAGE_BYTE, bytes([language_index]))
        uc.reg_write(UC_ARM_REG_R0, resource_id)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RETURN)
        uc.emu_start(0x00678674, RETURN, count=1000)
        if uc.reg_read(UC_ARM_REG_PC) != RETURN or uc.reg_read(UC_ARM_REG_SP) != STACK:
            raise RuntimeError("Native language-resource getter did not return cleanly")
        pointer = uc.reg_read(UC_ARM_REG_R0)
        base = SECTIONS["data"]["linked_base"]
        end = base + self.data_bytes
        raw = bytearray()
        for index in range(256):
            address = pointer + index * 2
            if not base <= address <= end - 2:
                raise ValueError("Resource pointer is outside initialized .data")
            pair = bytes(uc.mem_read(address, 2))
            if pair == b"\0\0":
                return {"resource_id": hex(resource_id), "language_index": language_index,
                        "pointer": hex(pointer), "text": raw.decode("utf-16le")}
            raw.extend(pair)
        raise ValueError("Resource exceeds the bounded text length")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    catalog = load_catalog()
    profile = catalog["profiles"][args.profile]
    image = args.candidate.read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    if digest != profile["output_sha256"]:
        raise ValueError("Candidate does not match the selected pinned profile")
    parsed, _ = records(decode(image))
    declared = profile.get("runtime_extensions", {})
    expanded = expand_built_main(parsed[0].payload, data_append_bytes=declared.get("data", 0))
    gui = RuntimeGui(parsed[0].payload, expanded)
    results = {name: gui.text(resource_id) for name, resource_id in RESOURCES.items()}
    features = resolve_features(catalog, profile["features"])
    if "nikon-firmware-label" in features and results["firmware"]["text"] != "Firmware POC v16":
        raise AssertionError("Actual Nikon resource getter did not return the intended firmware marker")
    if {"nikon-autooff-label", "nikon-autooff-all-labels"} & set(features) and results["auto_off_last"]["text"] != "60 min":
        raise AssertionError("Actual Nikon resource getter did not return the intended timer label")
    widget = []
    halfsteps = "exposure-halfstep30" in features
    if halfsteps or {"nikon-exposure-widget23", "nikon-exposure-widget23-v2"} & set(features):
        for index, code in enumerate(HALF_CODES if halfsteps else CODES):
            routed = index_handoff(parsed[0].payload, code)
            if routed != index:
                raise AssertionError(("ordinary index handoff", code, routed, index))
            result = widget_route(parsed[0].payload, expanded["data"], routed, format_text=True)
            expected = HALF_TEXTS[12 - index] if halfsteps else TEXTS[12 - index].replace("2.0", "2.3")
            if result["text"] != expected:
                raise AssertionError(("ordinary widget", code, result, expected))
            widget.append({"compact_code": code, "menu_index": index, "selected_text": result["text"],
                           "native_ascii_formatter_executed": True})
    locale_results = []
    if {"nikon-autooff-all-labels", "nikon-aeb13-labels", "nikon-aeb20-labels"} & set(features):
        for language in range(37):
            item = {"language_index": language}
            if "nikon-autooff-all-labels" in features:
                item["auto_off"] = gui.text(0x256, language)["text"]
                if not item["auto_off"].startswith("60"):
                    raise AssertionError((language, item))
            if {"nikon-aeb13-labels", "nikon-aeb20-labels"} & set(features):
                item["aeb"] = gui.text(0xC6, language)["text"]
                wanted = "±2.0" if "nikon-aeb20-labels" in features else "±1.3"
                if item["aeb"].replace(",", ".") != wanted:
                    raise AssertionError((language, item, wanted))
            locale_results.append(item)
    report = {"scope": "native Nikon text getter on the actual expanded bytes of the pinned combined image",
              "profile": args.profile, "candidate_sha256": digest, "resources": results,
              "runtime_program_unchanged": True, "external_call_stubs_used": False,
              "declared_data_append_bytes": declared.get("data", 0),
              "ordinary_widget_and_formatter_routes": widget, "locale_resource_checks": locale_results,
              "screen_rendering_verified": False, "camera_accessed": False}
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"profile": args.profile, "resources": results}, indent=2))


if __name__ == "__main__":
    main()
