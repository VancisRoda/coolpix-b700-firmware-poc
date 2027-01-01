"""Reversibly test the extended B700 exposure control after a physical update.

Default: read only. --run requests the selected ±2333 value and restores the
original zero. A pending local journal is restored before any new test.
USB readback proves a control path, not exposure in a captured image.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import comtypes.client

from . import verify_windows as w
from .probe_ptp_remap_windows import descriptor, save_journal, set_exposure


EXPECTED = [2333, 1666, 1333, 1000, 666, 333, 0,
            -333, -666, -1000, -1333, -1666, -2333]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Request target, read back and restore zero")
    parser.add_argument("--target", type=int, choices=(-2333, 2333), default=2333)
    parser.add_argument("--journal", type=Path, default=Path("build/extended_exposure_pending.json"))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    identity = w.camera_identifier()
    fingerprint = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    client = w.values()
    client.SetStringValue(w.key(w.CLIENT, 2), "B700 reversible extended exposure probe")
    client.SetUnsignedIntegerValue(w.key(w.CLIENT, 9), 0xC0000000)
    camera = comtypes.client.CreateObject(w.API.PortableDevice, interface=w.API.IPortableDevice)
    camera.Open(identity, client)
    original = None
    report = {"scope": "reversible PTP control readback; no firmware or image capture operation",
              "requested": args.target, "physical_exposure_verified": False}
    try:
        version = camera.Content().Properties().GetValues("DEVICE", None).GetStringValue(w.key(w.DEVICE, 3))
        before = descriptor(camera)
        report.update({"firmware_version": version, "before": before,
                       "extended_values_advertised": before["allowed_values"] == EXPECTED})
        if not args.run:
            report["status"] = "read_only"
            report["pending_restore_journal_exists"] = args.journal.exists()
            return
        if args.journal.exists():
            pending = json.loads(args.journal.read_text(encoding="utf-8"))
            if pending["camera_hash"] != fingerprint:
                raise RuntimeError("Pending restoration belongs to a different camera")
            previous = pending["original"]
            if previous not in before["allowed_values"]:
                raise RuntimeError("Original journaled value is not supported by the connected firmware")
            original = previous
            report["status"] = "restore_pending_only"
            return
        if ("V1.6" not in version or not before["writable_advertised"]
                or before["allowed_values"] != EXPECTED or before["current"] != 0):
            raise RuntimeError("Expected extended V1.6 descriptor with compensation at zero")
        original = before["current"]
        save_journal(args.journal, fingerprint, original)
        set_exposure(camera, args.target)
        result = descriptor(camera)["current"]
        report["readback_after_request"] = result
        report["requested_value_read_back"] = result == args.target
        if result != args.target:
            raise RuntimeError("Requested extended value was not read back")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            if original is not None:
                if descriptor(camera)["current"] != original:
                    set_exposure(camera, original)
                report["restored_to"] = descriptor(camera)["current"]
                report["restoration_verified"] = report["restored_to"] == original
                if report["restoration_verified"]:
                    args.journal.unlink(missing_ok=True)
                else:
                    report["restoration_error"] = "Original value was not read back; local journal retained"
        except Exception as exc:
            report["restoration_error"] = f"{type(exc).__name__}: {exc}"
        finally:
            camera.Close()
            output = json.dumps(report, indent=2) + "\n"
            if args.json:
                args.json.parent.mkdir(parents=True, exist_ok=True)
                args.json.write_text(output, encoding="utf-8")
            print(output, end="")
            if report.get("error") or report.get("restoration_error"):
                raise SystemExit(1)


if __name__ == "__main__":
    main()
