# Findings and unsuccessful experiments

This is an account of **one** physical B700 and multiple locally built firmware candidates, two of which were installed. “Observed” means read from a file or the camera; “inferred” means an interpretation that still needs testing. No camera serial, personal path, photo, or video is published. The key measurements are also in [observations.json](../evidence/observations.json) and [the one-byte control-path result](../evidence/ptp_remap_postflash.json).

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
| NDATA | 5,600,256 | 577,606,192 |
| IPL | 131,072 | 1,488,876 |
| PTBL | 4,096 | 4,171 |
| A9262 | 625,920 | 62,458,459 |
| VRM | 81,920 | 5,812,709 |

The five named rows now follow the literal leading tokens in the headers; `main` is a local label for the unnamed first record. Earlier revisions incorrectly assigned the positional labels NPROG/NDATA/IPL/SPF to records1–4. This metadata correction changes neither the section boundaries nor any pinned firmware hash. Names alone do not establish the runtime role of a section.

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

## Same-version official reinstall

The camera's 64 GB SD card was identified by capacity, filesystem, and the SHA-256 of its existing 4K clip; a separate 32 GB SD was left untouched. The modified update file on the correct card was replaced with Nikon's exact official V1.6 `firmware.bin` (SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`). A readback from the card matched that hash. The camera offered a **V1.6 → V1.6** update, and its owner reported completion and a normal restart.

After the official reinstall, Windows WPD read `COOLPIX B700 V1.6`; PTP `0x5010` again advertised **+2000 through −2000**, rather than the patched ±2333. This independently verifies that the modified descriptor was replaced by the stock descriptor on this camera. It is not a byte-for-byte dump of internal flash and does not establish recovery from a failed boot.

## Separate setter and visible-menu leads

Static ARM analysis of official V1.6 located a property-value handler at execution address `0x0010bb0c`. It subtracts property-code base `0x5001`; the `0x5010` branch starts around `0x0010bd34`. That branch compares the incoming value with a sequence of 333/334-step values through ±2000 and writes a compact signed code to a camera state byte. A getter at `0x0010b42c` reads that byte, and routines at `0x00140580` and `0x00140590` add it to a base value before writing image state. This is a separate path from the two 13-entry lists changed in the first POC and is consistent with the unchanged practical limit. Whether an out-of-range compact code changes sensor exposure, and the origin of the observed PTP response `0x2007`, still need testing.

The [source-only ARM emulation harness](../analysis/ptp_emulate.py) runs the **actual decoded official V1.6 instructions**, with a SHA-256 gate on `main.payload`; it does not simulate the full camera or USB protocol. The stock setter accepts 0, ±333, ±666, ±1000, ±1333, ±1666 and ±2000 and writes compact codes 0, ±3, ±7, ±10, ±13, ±17 and ±20. Its +500 and +2333 branches return −1 and leave the state byte unwritten. This matches the direction of the earlier USB observations but does not prove that the same return value caused USB response `0x2007`.

Running the same instructions with the two one-byte candidate changes in memory shows that `ptp-remap` changes **only** +1666 → internal +20, while `ptp-code23` changes **only** +2000 → internal +23. The unchanged getter converts +17 → +1666 and +20 → +2000, but +23 reaches its default-zero branch without writing a PTP value. A separate index conversion at `0x00174960` maps +20 → 0, 0 → 6, and −20 → 12; +23 also maps to 6, the zero-position index. That index is used by a later state-copy path at `0x001dbb5c`. Thus the +23 setter patch alone lacks both a PTP readback conversion and a distinct interface index. No emulation result establishes the physical exposure, displayed text, update safety, or USB response of either candidate.

The next immediate image-state path at `0x0014057c` adds the signed compact code to a base value and passes the result to `0x000ee0d4`, which stores its low byte at `0xc1cecc5c`. This local sequence contains no ±20 check; other consumers of that state and hardware limits remain unresolved. A missing clamp here is not proof that +23 produces more light in a captured image.

Two later parameter-building sequences at `0x00155454` and `0x00193004` load the signed byte at `0xc1cecc5c` and copy it to byte offset `0x71` of their output blocks. The [menu](../analysis/exposure_menu_probe.py) and [integrated](../analysis/exposure_integrated_probe.py) ARM probes now run both slices: an input state byte of 123 appears as 123 in both blocks, without a local clamp. This extends the traced path beyond the first state write. The meaning of byte `0x71` to the sensor/ISP, later validation and physical exposure still need verification.

Two other routines, at `0x0043a4fc` and `0x0043bf94`, each read byte `0x71` from an input structure and copy it to byte `0xcc` or `0xd1`, respectively, of a global structure rooted at `0xc1c97c74`. Isolated ARM emulation preserves an input of 123 in each copy. A call/data-flow link from the earlier parameter builders to these two routines has **not** been established; matching structure offsets alone cannot prove a continuous capture pipeline or an exposure effect.

The control-index setter at `0x001749fc` supplies a more direct lead for the visible menu than the second 32-bit list at `0x68d244`. It reads a **12-byte signed-code lookup** starting at main-payload offset `0x688b32`: `+20,+17,+13,+10,+7,+3,−3,−7,−10,−13,−17,−20`, with index 6 handled as zero in code. Emulating indices 0–12 gives exactly `+20,+17,+13,+10,+7,+3,0,−3,−7,−10,−13,−17,−20`. Five direct callers of this conversion occur at `0x00162908`, `0x00171560`, `0x001cb8f0`, `0x001d1920`, and `0x001e328c`; the converted code is stored at state offset `0x9b`. This identifies a candidate menu/control value source independent of the PTP descriptor lists. The actual rendered option labels and camera behavior still require tracing or observation.

A new [ARM probe](../analysis/exposure_menu_probe.py) changes that table's first code from +20 to +23, changes the inverse comparison at `0x001749a4`, and compensates the following negative-code offset at `0x001749b0`. It verifies all 13 index→code→index round trips and leaves the other 12 codes unchanged. Four same-length UTF-16LE `+2.0` labels at main-payload offsets `0x6ddeb8`, `0x6f0d1e`, `0x6f0da0` and `0x6fce40` are changed to rounded `+2.3`; two of these appear in explicit pointer arrays, but their active P-mode use is unverified. In the immediate image-state sequence `0x00140580`–`0x000ee0d4`, a test base of 100 produces byte 120 with stock code +20 and byte 123 with proposed +23. The seven-span `menu-code23` variant is pinned by [a source-only journal](../patches/exposure_menu_code23_v16.json) and was built and audited offline: eight actual main-payload bytes changed, all six record sums validated, and the other five records remained identical. This proves only arithmetic and packaging: the active P-mode menu, displayed value, later clamps, actual exposure and PTP getter remain unverified. The variant has not been installed.

An [integrated ARM probe](../analysis/exposure_integrated_probe.py) adds four instruction changes to that menu experiment. The PTP setter maps a **+2000 request** to internal code +23; the getter maps +23 to **+2333** using ARM `movw`, while the other enumerated positive and negative values retain their original mapping in emulation. A direct +2333 request still fails, and a previously stored +20 code would not have the former readback. The eleven-span [source-only journal](../patches/exposure_integrated_code23_v16.json) builds an unflashed file with fifteen changed main-payload bytes, validated sums and unchanged other records; [sanitized audit](../evidence/integrated_code23_audit.json). This is a deliberately asymmetric control-path test, not evidence that the camera exposes, measures or applies +2⅓ EV.

Further tracing found an on-screen exposure-value selector at `0x0022e700` that compares compact codes to +20, +17 and the other stock values before choosing a label. The first integrated candidate sends +23 through its fallthrough path, despite patching the `+2.0` string. A [V2 ARM probe](../analysis/exposure_display_probe.py) changes the +20 comparison to +23 and adjusts the negative-value offset; +23 then selects the patched `+2.3` label at `0x007b0d1e`, and all other probed code-to-label paths match stock. A neighboring selector at `0x0022e88c` maps menu index zero to a second patched `+2.3` label at `0x007b0da0`; its 13 index routes remain unchanged. Both selectors are called by a larger UI-rendering routine at `0x0022f808`. This still does not prove that the active P-mode display or capture pipeline uses them. The [V2 patch journal](../patches/exposure_integrated_code23_v2_v16.json) and [audit](../evidence/integrated_code23_v2_audit.json) pin an unflashed 17-byte candidate. The first integrated variant remains documented as superseded.

Two one-instruction candidates were built from official V1.6. The `ptp-remap` variant maps accepted PTP +1666 input to the already supported internal +20 code. It was installed and its readback was tested on the running camera, as described below. The other maps +2000 to untested internal +23; its missing getter and interface-index conversions make it an incomplete, unflashed candidate. A camera capture is still required before claiming a physical exposure change.

On the B700 restored to official V1.6, a reversible PTP +1666 request returned +1666 and was restored to zero; [sanitized stock baseline](../evidence/ptp_remap_stock_baseline.json). The connected camera exposed the correct 64 GB SD as PTP storage `0x00010001`, containing the expected DCIM files. A trial to create the required `firmware` folder through Windows WPD returned a COM error. A direct PTP `SendObjectInfo` trial for a new root association transferred its ObjectInfo dataset but returned **`0x200F`**, which [CIPA identifies as Access Denied](https://www.cipa.jp/std/documents/e/DC_001_2003_Rev2.pdf#page=94). A readback showed only the original `DCIM` folder; [sanitized probe result](../evidence/usb_sd_folder_probe.json). This specific USB method did not stage a file. It does not prove that every possible USB method is blocked; the SD-reader route was used for the next update.

The B700's 64 GB SD was then identified by its exact capacity and the SHA-256 of an existing clip; a separate empty reader was ignored. The official V1.6 file on that card had the expected stock hash. It was replaced through the reader with the one-byte `ptp-remap` candidate (SHA-256 `8554dde7b9f1d7a64b7cfe1fcbeb3a986cdc2c3eb553970548dfd0ad107063f9`), verified by readback, and safely ejected. The owner reported completing the **V1.6 → V1.6** update and a normal restart. Windows WPD then reported `COOLPIX B700 V1.6`. A reversible PTP request for +1666 returned **+2000**, versus +1666 on official V1.6, and a final read confirmed restoration to zero. This is [direct evidence of a changed running control path](../evidence/ptp_remap_postflash.json), not yet evidence that a photo receives different exposure or that the ±2 EV range expanded. The menu was not expected to gain a new value from this one-byte patch.

The English UTF-16LE menu string `Firmware version` is present at main-payload offset `0x6deb60` and is referenced by menu data. A same-length `Firmware POC v16` candidate was built offline from official V1.6, with the other five records unchanged. Its on-camera display has **not yet been tested**.

## V1.7 package-label probe, not flashed

The exact official V1.6 image was rebuilt with only the version fields in all six container headers labelled V1.7. Every payload remained V1.6 and byte-identical to the official input. The resulting probe (SHA-256 `eabe8be687b190895f9cfa223669a6aee0e3df2ddf82d463f50945ac58ef9430`) was placed on the identified camera SD card. The owner reported that the update menu showed **“Ver. 1.7”** and did not confirm the update. The probe was removed from the card and replaced with the exact official V1.6 file, verified by readback. The camera itself remained on official V1.6. See [the version-probe procedure](VERSION_PROBE.md).

## Video and diagnostic leads — no patch flashed

Three mode-table entries select 3840 × 2160. ARM functions around `0x004f80dc` and `0x004f813c` select dimensions; `0x003fc200` builds recorder parameters; `0x00404a00` recognizes 3840 × 2160. Nearby values `138` and `82` participate in geometry validation but are **not established bitrates**. Words equal to 60,000,000, 100,000,000, and 120,000,000 lack a traced connection to the H.264 rate controller. The literal 75,000,000 was not found in the six decoded sections. No video-rate change was attempted on hardware.

For the requested **1280 × 960 / 30 fps 4:3** experiment, a [hash-gated table scanner](../analysis/video_mode_scan.py) confirms four internal 1280 × 720 entries and one 1024 × 768 entry, but no 1280 × 960 entry. Nikon's [reference manual](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=164) documents normal 720/30p as 1280 × 720 16:9 and HS 640 × 480 as the only listed 4:3 movie. A recorder-setup branch at `0x00404a00` recognizes 1280 × 720, not 1280 × 960. The internal 1024 × 768 entry has not been linked to a selectable movie mode. See [the video feasibility note](VIDEO_OPEN_GATE.md); no geometry patch has been built or flashed.

The [video-path probe](../analysis/video_path_probe.py) runs the original ARM mode-class function `0x003fbf6c` and extracts adjacent movie-option resource entries. It reports class 0 for internal mode 6 (1024 × 768) and the 1280 × 720 pair 13/14, class 4 for the 1280 × 720 pair 23/24, and class 6 for 4K modes 29–31. The menu resource table separately exposes `720/30p`, `HS 480/4×` and `HS 720/2×` labels. There is no proven menu-ID-to-internal-mode-ID mapping yet. Initialization at `0x000cca60` installs height-scale callback `0x000ce0c8` in RAM at `0xc1d29314`; emulation returns 0 for modes 6, 13, 14, 23 and 24. The earlier geometry override checks descriptor positions 0 and 3: all four 720p modes return 0,0, whereas mode 6 returns 0,1 and may take a runtime size. These results narrow the stock selector behavior without proving a sensor readout window or a selectable 4:3 recording path. [Sanitized results](../evidence/video_path_probe.json).

A new matched RAW/movie pair from the same B700 shows a stock 640 × 480 movie covering **95.7–96.9%** of its still's width and **95.8–97.0%** of its height across four early frames. The earlier stock 720/30p pair covered only **72.8–73.4%** of its own still's height. Visual inspection confirmed the new pair shares a scene and framing; the different pairs were shot at different scenes and possibly zooms. This establishes a stock 4:3 movie path with wider vertical scene coverage relative to its own still, without proving 1280 × 960 / 30 fps or a native 960-line readout. The source media remain private; [measurements](../evidence/hs480_fov.json) and [method](../analysis/compare_fov.py) are public. Three internal 640 × 480 entries (IDs 1, 5 and 32) remain unmapped to the recorded menu choice.

The firmware includes strings for `memdump`, `getprop`, `setprop`, `DEBUG_USB_MODE`, `ESTEG.DBG`, and `nanddat.bin`. Their presence does not prove that a retail B700 exposes a usable debug shell or flash dump. Four speculative PTP property-descriptor probes (`0xD055`, `0xD003`, `0xD01D`, `0xD1D8`) returned property-not-supported `0x200A`. No original V1.0 flash dump or verified recovery path was obtained.

## Related work and limits of comparison

The [P610 NativeDNG project](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools/blob/main/native-dng-1.0/VALIDATION.md) reports modified firmware working on one COOLPIX P610. Its published container-transform findings informed this investigation; the code here was implemented independently. A P610 result cannot establish B700 safety or feature behavior. Other Nikon reports show both [successful patches](https://github.com/simeonpilgrim/nikon-firmware-tools/issues/102) and [severe failures](https://github.com/simeonpilgrim/nikon-firmware-tools/issues/172). None supplies a brick rate for this B700 candidate.
