# Offline variants awaiting functional tests

These three variants are **built and audited offline, but none was installed**. Their output hashes verify reproduction of a candidate file, not its behavior or safety on a camera. The B700 used in this study is currently back on official V1.6.

| Variant | Decoded main-payload change | Pinned output SHA-256 | Intended observation |
| --- | --- | --- | --- |
| `menu-label` | `0x6deb60`: same-length UTF-16LE `Firmware version` → `Firmware POC v16` | `b9f136afface042445c358232c63d4e4b28e22d5006d200ec86fe38d12d14918` | Whether the English Setup menu label changes on screen. The camera recognized this file as a V1.6 update, but it was not installed. |
| `ptp-remap` | `0x4bd7c`: ARM `moveq r0,#0x11` → `moveq r0,#0x14` | `8554dde7b9f1d7a64b7cfe1fcbeb3a986cdc2c3eb553970548dfd0ad107063f9` | Whether PTP +1666 becomes the already supported internal +20 exposure code. Requires USB readback and matched photos. |
| `ptp-code23` | `0x4bd88`: ARM `moveq r0,#0x14` → `moveq r0,#0x17` | `5b6b11e4ba98979f12d0990a5b6fdf332438980a77d383950c422ae9ef036ce9` | Whether PTP +2000 can select internal +23 and change captured exposure. Other routines may reject that code. |

All three start from [the exact official V1.6 image](https://downloadcenter.nikonimglib.com/en/download/fw/440.html), keep its size, validate the six section sums, and leave the other five records unchanged. The two PTP variants change one instruction byte each. The menu variant changes seven actual main-payload bytes in one 32-byte string span. Their patch journals are in [`patches/`](../patches/).

To build one locally after obtaining Nikon's file:

```powershell
python -m b700poc.build --stock "C:\path\to\B700Update\firmware\firmware.bin" --variant ptp-remap --experimental --output "build\ptp-remap.bin"
```

Substitute `menu-label` or `ptp-code23` for another variant. The default `descriptor` variant remains the only one documented as physically installed. There is no demonstrated exposure extension or video-bitrate increase. A same-version official V1.6 reinstall worked on one booting camera, but that does not recover a failed boot.
