"""Emulate an unflashed coordinated B700 V1.6 exposure-control experiment.

The PTP +2000 request is deliberately remapped to compact +23, while a getter
for +23 would report +2333. This mismatch is part of the experiment, not a
claim of an extended PTP input range. Reads only local official main.payload.

Run: python analysis/exposure_integrated_probe.py --main build/main.payload
Requires: pip install unicorn
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from exposure_menu_probe import (
    EXPECTED_CODES, PATCHES as MENU_PATCHES, capture_param_copies,
    capture_param_forwarders, image_addition,
)
from ptp_emulate import MAIN_BASE, MAIN_SHA256, display_index, getter, menu_index_to_code, setter


EXTRA_PATCHES = (
    (0x0010BD88, "1400a003", "1700a003"),  # PTP +2000 request -> compact +23
    (0x0010B480, "030050e2", "060050e3"),  # getter recognizes +23
    (0x0010B488, "280090e2", "250090e2"),  # retain negative mapping
    (0x0010B4F4, "7d0ea0e3", "1d0900e3"),  # mov #2000 -> movw #2333
)
PATCHES = MENU_PATCHES + EXTRA_PATCHES


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    args = parser.parse_args()
    original = args.main.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    if digest != MAIN_SHA256:
        parser.error(f"Expected official V1.6 main.payload SHA-256 {MAIN_SHA256}; got {digest}")
    patched = bytearray(original)
    for address, before_hex, after_hex in PATCHES:
        offset = address - MAIN_BASE
        before, after = bytes.fromhex(before_hex), bytes.fromhex(after_hex)
        if patched[offset:offset + len(before)] != before:
            raise RuntimeError(f"Unexpected official bytes at {address:#x}")
        patched[offset:offset + len(after)] = after

    codes = tuple(menu_index_to_code(patched, i) for i in range(13))
    indices = tuple(display_index(patched, code) for code in codes)
    assert codes == EXPECTED_CODES and indices == tuple(range(13))

    expected_ptp = (333, 666, 1000, 1333, 1666, -333, -666, -1000, -1333, -1666, -2000)
    for value in expected_ptp:
        assert setter(patched, value) == setter(original, value)
    assert setter(patched, 2000) == {"status": 0, "state_code": 23}
    assert setter(patched, 2333) == {"status": -1, "state_code": None}
    assert getter(patched, 23) == {"branch": "value", "ptp_value": 2333}
    for code in (17, 13, 10, 7, 3, -3, -7, -10, -13, -17, -20):
        assert getter(patched, code) == getter(original, code)
    assert image_addition(patched, 23) == 123
    assert capture_param_copies(patched, 123) == [123, 123]
    assert capture_param_forwarders(patched, 123) == [123, 123]

    print(json.dumps({
        "scope": "in-memory ARM emulation only; no physical exposure verification",
        "patch_count": len(PATCHES),
        "menu_codes": list(codes),
        "menu_indices_round_trip": True,
        "ptp_set_2000": setter(patched, 2000),
        "ptp_set_2333": setter(patched, 2333),
        "ptp_get_compact_23": getter(patched, 23),
        "image_state_for_base_100_code_23": image_addition(patched, 23),
        "parameter_builder_copies_for_state_123": capture_param_copies(patched, 123),
        "independent_struct_forwarders_for_field_123": capture_param_forwarders(patched, 123),
        "active_p_mode_and_physical_exposure_verified": False,
    }, indent=2))


if __name__ == "__main__":
    main()
