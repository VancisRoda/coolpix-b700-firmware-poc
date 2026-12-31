"""Compare the stock and experimental +1666 EV PTP control paths on a B700.

Windows and comtypes are required. The default command only reads the camera.
``--run`` sets the advertised +1666 value once, reads it back, and restores
the original setting. A local journal allows a later run to restore after an
interruption. This does not write firmware or prove a physical exposure change.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import struct
from pathlib import Path

import comtypes.client

from . import verify_windows as w


PROPERTY = 0x5010
TARGET = 1666
STOCK_ALLOWED = [2000, 1666, 1333, 1000, 666, 333, 0,
                 -333, -666, -1000, -1333, -1666, -2000]


def set_exposure(camera, value: int) -> None:
    payload = struct.pack("<h", value)
    types = comtypes.client.GetModule("PortableDeviceTypes.dll")
    args = comtypes.client.CreateObject(
        types.PortableDevicePropVariantCollection,
        interface=w.API.IPortableDevicePropVariantCollection,
    )
    variant = w.API.tag_inner_PROPVARIANT()
    variant.vt = 19  # VT_UI4: PTP property code.
    getattr(variant, w.API.tag_inner_PROPVARIANT._fields_[-1][0]).ulVal = PROPERTY
    args.Add(variant)
    start = w.request(14)
    start.SetUnsignedIntegerValue(w.key(w.MTP, 1001), 0x1016)
    start.SetIPortableDevicePropVariantCollectionValue(w.key(w.MTP, 1002), args)
    start.SetUnsignedLargeIntegerValue(w.key(w.MTP, 1007), len(payload))
    result = w.send(camera, start)
    context = result.GetStringValue(w.key(w.MTP, 1006))
    try:
        send = w.request(16)
        send.SetStringValue(w.key(w.MTP, 1006), context)
        send.SetUnsignedIntegerValue(w.key(w.MTP, 1010), len(payload))
        buffer = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
        send.SetBufferValue(w.key(w.MTP, 1012), buffer, len(payload))
        result = w.send(camera, send)
        written = result.GetUnsignedIntegerValue(w.key(w.MTP, 1011))
        if written != len(payload):
            raise OSError(f"Incomplete PTP transfer: {written}/{len(payload)}")
    finally:
        end = w.request(17)
        end.SetStringValue(w.key(w.MTP, 1006), context)
        result = w.send(camera, end)
    response = result.GetUnsignedIntegerValue(w.key(w.MTP, 1003))
    if response != 0x2001:
        raise OSError(f"PTP SetDevicePropValue response 0x{response:04X}")


def descriptor(camera) -> dict:
    return w.parse_exposure(w.exposure_dataset(camera))


def save_journal(path: Path, camera_hash: str, original: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"camera_hash": camera_hash, "original": original}) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Set +1666, read it back, and restore")
    parser.add_argument("--journal", type=Path, default=Path("build/ptp_remap_pending.json"))
    parser.add_argument("--json", type=Path, help="Optional local report path")
    args = parser.parse_args()
    identity = w.camera_identifier()
    camera_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    client = w.values()
    client.SetStringValue(w.key(w.CLIENT, 2), "B700 reversible exposure remap probe")
    client.SetUnsignedIntegerValue(w.key(w.CLIENT, 9), 0xC0000000)
    camera = comtypes.client.CreateObject(w.API.PortableDevice, interface=w.API.IPortableDevice)
    camera.Open(identity, client)
    report: dict = {"probe": "PTP 0x5010 +1666; no firmware write"}
    original: int | None = None
    try:
        version = camera.Content().Properties().GetValues("DEVICE", None).GetStringValue(
            w.key(w.DEVICE, 3))
        before = descriptor(camera)
        report.update({"firmware_version": version, "before": before})
        if not args.run:
            report["status"] = "read_only"
            return
        if ("V1.6" not in version or not before["writable_advertised"]
                or before["allowed_values"] != STOCK_ALLOWED):
            raise RuntimeError("Expected V1.6 with the stock exposure property enumeration")
        if args.journal.exists():
            pending = json.loads(args.journal.read_text(encoding="utf-8"))
            if pending["camera_hash"] != camera_hash:
                raise RuntimeError("Pending journal belongs to a different camera")
            original = pending["original"]
            report["status"] = "restore_pending_only"
            return
        if before["current"] != 0 or TARGET not in before["allowed_values"]:
            raise RuntimeError("Set exposure compensation to zero before this probe")
        original = before["current"]
        save_journal(args.journal, camera_hash, original)
        set_exposure(camera, TARGET)
        after = descriptor(camera)
        report["after_set"] = after["current"]
        report["ptp_remap_observed"] = after["current"] == 2000
        report["stock_behavior_observed"] = after["current"] == TARGET
        if after["current"] not in (TARGET, 2000):
            report["error"] = f"Unexpected readback after +1666: {after['current']}"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            if original is not None:
                current = descriptor(camera)["current"]
                if current != original:
                    set_exposure(camera, original)
                restored = descriptor(camera)["current"]
                report["restored_to"] = restored
                report["restoration_verified"] = restored == original
                if restored == original:
                    args.journal.unlink(missing_ok=True)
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
