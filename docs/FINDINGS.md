# Findings and unsuccessful experiments

This is an account of **one** physical B700 and one locally built firmware candidate. “Observed” means read from a file or the camera; “inferred” means an interpretation that still needs testing. No camera serial, personal path, photo, or video is published. The key measurements are also in [observations.json](../evidence/observations.json).

## Baseline and official package

| Item | Observation |
| --- | --- |
| Camera before update | COOLPIX B700 V1.0, USB VID:PID `04B0:0231` |
| Original 4K clip | 20.02 s, 3840 × 2160, H.264, 29.97 fps, 600 video packets |
| Video payload rate | 74.7035 Mb/s mean; one-second bins 70.222–81.633 Mb/s |
| Official source | [Nikon B700 V1.6](https://downloadcenter.nikonimglib.com/en/download/fw/440.html), listed for V1.0–V1.5 |
| Official `firmware.bin` | 20,854,528 bytes; SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6` |

The 4K clip is a single moving-scene baseline, **not** a bitrate stress test or proof that a particular constant controls the encoder. Its video payload rate differs from a container-level bitrate, which includes other streams and overhead. The H.264 SPS did not identify a usable bitrate parameter.

## Container and code observations

The official image decodes using a reversible 16-byte block permutation plus byte substitution. Re-encoding the unmodified decoded image reproduced the official file byte for byte. The B700 image has six records with 256-byte headers and byte-sum fields:

| Record | Payload bytes | Declared SUM |
| --- | ---: | ---: |
| main | 14,409,728 | 1,342,432,823 |
| NPROG | 5,600,256 | 577,606,192 |
| NDATA | 131,072 | 1,488,876 |
| IPL | 4,096 | 4,171 |
| SPF | 625,920 | 62,458,459 |
| VRM | 81,920 | 5,812,709 |

An ARM routine around execution address `0x001be88c` visibly sums section bytes and compares the value with a header field before processing the records. That observation supports the SUM check implemented here. It does **not** prove that no other authentication or runtime validation exists.

The main payload contains ARM code and data. A focused Ghidra import used ARM little-endian with image base `0x000c0000`. The binary contains `EV9x_DevEnv`, `SANYO`, and `XACTI` strings, and a `BCM4343WA1` wireless-module identification. These are software observations, not physical chip identification.

## Exposure compensation path

PTP `GetDevicePropDesc` for property `0x5010` on V1.0 returned an INT16 property with 13 advertised values from +2000 to −2000 (units of 1/1000 EV). A +333 request succeeded and was restored to 0. Before flashing, +2333 and +500 requests both returned `0x2007` and did not change the value. Since +500 also failed despite lying inside ±2000, those failures alone did not identify the limiting condition.

Two matching 13-value lists were found in official V1.6 `main.payload` at offsets `0x685d2a` and `0x68d244`. The first has a traced path into the PTP descriptor builder around execution address `0x0010ae40`; the second sits amid other option arrays, but its consumer is not established. The patch journal changes only the positive and negative endpoints of both lists. It does not change the list length, executable instructions, other records, or the main-record byte sum.

The locally generated candidate matched SHA-256 `e624eedc951b9b6664cbd385349aad4f5fdf13be8333ee0e952c0ebabb82f9ef`. An independent comparison of decoded stock and candidate found **exactly eight changed payload bytes**, all at the four journal spans. The candidate was copied through a card reader to the camera-formatted SD card and read back with the same SHA-256 before installation. The other SD present in the computer was not used.

## Physical update and post-update tests

The B700 update screen offered **V1.0 → V1.6**. The camera reported completion, restarted, and its version screen showed V1.6. Windows WPD then independently returned `COOLPIX B700 V1.6`. PTP `0x5010` returned the **patched** endpoints +2333 and −2333. That readback, tied to the exact patch journal and output hash, is evidence that modified data was installed and used by the running firmware.

The P-mode exposure compensation menu still stopped at **+2.0 EV**. A reversible +2333 PTP SetDevicePropValue attempt returned `0x2007` (IncompleteTransfer) and left the current setting at 0. A +333 attempt through the same path succeeded and was restored to 0. Therefore **the practical exposure limit is not shown to be changed**. The precise validation failure behind `0x2007` remains unresolved; do not relabel it “invalid property value.”

Windows WPD briefly hung at `IPortableDevice.Open` during post-update checks. After the camera was put in P mode and reconnected, version and descriptor reads succeeded. This observation does not establish whether the mode change, reconnection, or device timing resolved the hang.

## Video and diagnostic leads — no patch flashed

Three mode-table entries select 3840 × 2160. ARM functions around `0x004f80dc` and `0x004f813c` select dimensions; `0x003fc200` builds recorder parameters; `0x00404a00` recognizes 3840 × 2160. Nearby values `138` and `82` participate in geometry validation but are **not established bitrates**. Words equal to 60,000,000, 100,000,000, and 120,000,000 lack a traced connection to the H.264 rate controller. The literal 75,000,000 was not found in the six decoded sections. No video-rate change was attempted on hardware.

The firmware includes strings for `memdump`, `getprop`, `setprop`, `DEBUG_USB_MODE`, `ESTEG.DBG`, and `nanddat.bin`. Their presence does not prove that a retail B700 exposes a usable debug shell or flash dump. Four speculative PTP property-descriptor probes (`0xD055`, `0xD003`, `0xD01D`, `0xD1D8`) returned property-not-supported `0x200A`. No original V1.0 flash dump or verified recovery path was obtained.

## Related work and limits of comparison

The [P610 NativeDNG project](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools/blob/main/native-dng-1.0/VALIDATION.md) reports modified firmware working on one COOLPIX P610. Its published container-transform findings informed this investigation; the code here was implemented independently. A P610 result cannot establish B700 safety or feature behavior. Other Nikon reports show both [successful patches](https://github.com/simeonpilgrim/nikon-firmware-tools/issues/102) and [severe failures](https://github.com/simeonpilgrim/nikon-firmware-tools/issues/172). None supplies a brick rate for this B700 candidate.
