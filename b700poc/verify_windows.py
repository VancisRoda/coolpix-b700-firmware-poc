"""Read B700 firmware version and exposure descriptor over Windows WPD/PTP.

Requires Windows and `pip install comtypes`. This command is read-only and
prints no device serial number or local device identifier.
"""

import argparse
import ctypes
import json
import struct
from pathlib import Path

import comtypes
import comtypes.client


API = comtypes.client.GetModule("PortableDeviceApi.dll")
CLIENT = "{204D9F0C-2292-4080-9F42-40664E70F859}"
DEVICE = "{26D4979A-E643-4626-9E2B-736DC0C92FDC}"
COMMON = "{F0422A9C-5DC8-4440-B5BD-5DF28835658A}"
MTP = "{4D545058-1A2E-4106-A357-771E0819FC56}"
EXPECTED = [2333, 1666, 1333, 1000, 666, 333, 0, -333, -666, -1000, -1333, -1666, -2333]


def key(group, number):
    return API._tagpropertykey(comtypes.GUID(group), number)


def values():
    return comtypes.client.CreateObject(
        "{0C15D503-D017-47CE-9016-7B3F978721CC}", interface=API.IPortableDeviceValues
    )


def camera_identifier():
    manager = comtypes.client.CreateObject(API.PortableDeviceManager, interface=API.IPortableDeviceManager)
    count = ctypes.c_ulong()
    manager._IPortableDeviceManager__com_GetDevices(None, ctypes.byref(count))
    pointers = (ctypes.c_void_p * count.value)()
    manager._IPortableDeviceManager__com_GetDevices(
        ctypes.cast(pointers, ctypes.POINTER(ctypes.c_wchar_p)), ctypes.byref(count)
    )
    try:
        matches = [ctypes.wstring_at(p) for p in pointers if "vid_04b0&pid_0231" in ctypes.wstring_at(p).lower()]
    finally:
        for pointer in pointers:
            ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(pointer))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one B700 over USB; found {len(matches)}")
    return matches[0]


def request(command):
    parameters = values()
    parameters.SetGuidValue(key(COMMON, 1001), comtypes.GUID(MTP))
    parameters.SetUnsignedIntegerValue(key(COMMON, 1002), command)
    return parameters


def send(camera, parameters):
    result = camera.SendCommand(0, parameters)
    status = result.GetErrorValue(key(COMMON, 1003))
    if status:
        raise OSError(f"WPD HRESULT 0x{status & 0xFFFFFFFF:08X}")
    return result


def exposure_dataset(camera):
    types = comtypes.client.GetModule("PortableDeviceTypes.dll")
    arguments = comtypes.client.CreateObject(
        types.PortableDevicePropVariantCollection, interface=API.IPortableDevicePropVariantCollection
    )
    variant = API.tag_inner_PROPVARIANT()
    variant.vt = 19  # VT_UI4: PTP property code.
    getattr(variant, API.tag_inner_PROPVARIANT._fields_[-1][0]).ulVal = 0x5010
    arguments.Add(variant)
    start = request(13)  # MTP command with incoming data phase.
    start.SetUnsignedIntegerValue(key(MTP, 1001), 0x1014)  # GetDevicePropDesc.
    start.SetIPortableDevicePropVariantCollectionValue(key(MTP, 1002), arguments)
    result = send(camera, start)
    context = result.GetStringValue(key(MTP, 1006))
    chunks = []
    try:
        remaining = result.GetUnsignedLargeIntegerValue(key(MTP, 1007))
        if remaining > 4096:
            raise ValueError("Exposure descriptor unexpectedly large")
        while remaining:
            read = request(15)
            read.SetStringValue(key(MTP, 1006), context)
            read.SetUnsignedIntegerValue(key(MTP, 1008), remaining)
            buffer = (ctypes.c_ubyte * remaining)()
            read.SetBufferValue(key(MTP, 1012), buffer, remaining)
            result = send(camera, read)
            received = result.GetUnsignedIntegerValue(key(MTP, 1009))
            pointer, allocated = result.GetBufferValue(key(MTP, 1012))
            try:
                if not 0 < received <= min(remaining, allocated):
                    raise ValueError("Invalid PTP transfer length")
                chunks.append(ctypes.string_at(pointer, received))
            finally:
                ctypes.windll.ole32.CoTaskMemFree(pointer)
            remaining -= received
    finally:
        end = request(17)
        end.SetStringValue(key(MTP, 1006), context)
        response = send(camera, end).GetUnsignedIntegerValue(key(MTP, 1003))
    if response != 0x2001:
        raise OSError(f"PTP response 0x{response:04X}")
    return b"".join(chunks)


def parse_exposure(data):
    code, kind, writable = struct.unpack_from("<HHB", data)
    if code != 0x5010 or kind != 3:
        raise ValueError("Unexpected exposure descriptor")
    default, current, form, count = struct.unpack_from("<hhBH", data, 5)
    if form != 2 or count > 64:
        raise ValueError("Expected a bounded enumeration")
    allowed = list(struct.unpack_from("<" + "h" * count, data, 12))
    if len(data) != 12 + count * 2:
        raise ValueError("Trailing or missing descriptor bytes")
    return {"code": "0x5010", "writable_advertised": bool(writable),
            "factory_default": default, "current": current, "allowed_values": allowed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="Optional report path; omit to print only")
    args = parser.parse_args()
    client = values()
    client.SetStringValue(key(CLIENT, 2), "B700 POC read-only verifier")
    # WPD requires this session access for MTP-extension reads.
    client.SetUnsignedIntegerValue(key(CLIENT, 9), 0xC0000000)
    camera = comtypes.client.CreateObject(API.PortableDevice, interface=API.IPortableDevice)
    camera.Open(camera_identifier(), client)
    try:
        props = camera.Content().Properties().GetValues("DEVICE", None)
        version = props.GetStringValue(key(DEVICE, 3))
        exposure = parse_exposure(exposure_dataset(camera))
    finally:
        camera.Close()
    report = {"firmware_version": version, "exposure_descriptor": exposure,
              "poc_descriptor_detected": "V1.6" in version and exposure["allowed_values"] == EXPECTED}
    output = json.dumps(report, indent=2) + "\n"
    if args.json:
        args.json.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
