# 🔬 COOLPIX B700 Firmware Mod Lab

[Leer en español](LEEME.es.md)

**A real B700 accepted two modified V1.6 updates and booted. The second changed a running PTP control path: a +1⅔ EV USB request now reads back as +2 EV, whereas official V1.6 returned +1⅔ EV. The camera still does not offer more than ±2 EV in its menu; a +2⅓ EV exposure has not been demonstrated. This is a functional firmware-control POC, not a practical feature unlock.**

> [!CAUTION]
> **Do not try this on a camera you want to keep.** Flashing modified firmware can make it unusable, and there is no verified B700 recovery method. Be prepared to lose the entire camera. Offline checks and successful boots on one unit do not predict the outcome on another unit. There is no reliable numerical brick probability. Use this research at your own risk. See [Risks](docs/RISKS.md).

## New modular research base

The [modular builder](docs/MODPACK.md) now composes exact source-only journals for ordinary exposure control and its actual Nikon widget, wider AEB spacing, localized 60-minute Auto-off labels and a traced nominal 4K bitrate branch. The exposure profiles offer either ±2⅓ endpoints or a complete [±3 EV half-step scale](docs/EXPOSURE_HALFSTEP30_LAB.md). Their baseline A32 control code preserves the stock flash inverse path and is tested with an explicit ARM926 model. Actual packed files passed bounded native-code and resource probes; **the new modular profiles have not been installed on the camera**.

The real Fn dispatch now supports a tenth-assignment AEB prototype with the original Nikon GUI constraints and complete native SDK-return checks, integrated in Fn v2 and Toolbox v3/v4. A complete MODS menu and 1280 × 960 / 30 fps with additional scene coverage remain development goals. The diagnostic encoder-only 960 change stretches its source and is not an open-gate implementation.

See the [research report](docs/RESEARCH_REPORT.md), [runtime RAM resources](docs/RUNTIME_SECTIONS.md), [exposure lab](docs/EXPOSURE_FEATURES_LAB.md), [menu lab](docs/MENU_MODS_LAB.md), [video lab](docs/VIDEO_RESEARCH_LAB.md) and [partial function atlas](docs/FUNCTION_ATLAS.md). Historical candidates remain documented, including a shared flash-mapping regression and a `MOVW` instruction rejected by the later explicit CPU-model test. The catalog marks those revisions as superseded.

## What happened

1. A physical COOLPIX B700 reported **V1.0**. Its 20.02-second 4K sample averaged **74.7035 Mb/s of H.264 video payload**.
2. I decoded Nikon's official **V1.6** update, identified six checksummed records, and found two 13-entry tables containing exposure values from +2000 to −2000 (thousandths of an EV).
3. I changed the endpoints in both tables to **+2333 and −2333**. Only **8 decoded payload bytes** changed; the output kept the original size and the same main-record byte sum. Its exact SHA-256 is `e624eedc951b9b6664cbd385349aad4f5fdf13be8333ee0e952c0ebabb82f9ef`.
4. The modified V1.6 file was placed on the camera's SD card and the camera's update menu offered **V1.0 → V1.6**. The update completed, the camera restarted, and Windows WPD independently read **COOLPIX B700 V1.6**.
5. PTP property `0x5010` then reported `±2333` as advertised options. The camera's P-mode compensation menu still stopped at **+2.0 EV**. Setting `+2333` over PTP returned `0x2007` and left the current value at 0. The same PTP path accepted `+333`, and the setting was restored to 0.
6. The same booting B700 accepted an **official V1.6 → V1.6 reinstall**. USB then reported the stock `0x5010` endpoints **±2000** again. This verifies reversal of the patched descriptor on that camera; it does not provide unbrick recovery.
7. A second modified **V1.6 → V1.6** update changed one decoded ARM instruction byte. The owner reported a normal restart; USB reported V1.6. A reversible PTP `+1666` request then read back `+2000`, compared with `+1666` on official V1.6. The setting was restored to zero. This verifies a running control-path change, not a wider exposure range or a measured image difference.

**Observed result:** custom data and then a patched control path ran on the B700. **Unresolved result:** the effective exposure limit did not move. No 4K bitrate patch was flashed. Details: [Findings](docs/FINDINGS.md), [first update evidence](evidence/observations.json), and [one-byte control-path evidence](evidence/ptp_remap_postflash.json).

A separate [V1.7 label probe](docs/VERSION_PROBE.md) made the camera's update menu display **“Ver. 1.7”** by changing package headers only. It was **never installed**; the camera stayed on official V1.6. The probe was removed from the SD card afterward. This shows how the menu reads version metadata, not that V1.7 firmware exists.

Six further [patch variants](docs/EXPERIMENTAL_PATCHES.md) target an English menu label and exposure controls. One, `ptp-remap`, was installed and its PTP behavior verified; the other five have only offline audits. Building a nondefault variant requires `--variant <name> --experimental`; the default command below builds the camera-tested descriptor POC.

A [reproducible ARM emulation](analysis/ptp_emulate.py) now confirms the setter's enumerated values, identifies a separate 12-byte control-index table, and shows that the experimental +23 code has no matching getter conversion or distinct interface index. It is an incomplete candidate; there is still no verified exposure extension.

A separate [menu-path emulation](analysis/exposure_menu_probe.py) tests a seven-span change that maps the first menu position to +23 and back while preserving the other positions, replaces four `+2.0` labels with the rounded text `+2.3`, and checks the immediate image-state addition. The corresponding `menu-code23` package was built and audited offline. It has not been installed or measured on a camera.

Further [runtime-section research](docs/RUNTIME_SECTIONS.md) located and expanded Nikon's initialized RAM resources and a small RAM program. This exposed actual language/Fn tables and a separate ordinary-exposure widget. Earlier raw-label and shared inverse-mapping experiments require revised GUI interpretation; new combinations remain experimental and uninstalled.

An [integrated emulation](analysis/exposure_integrated_probe.py) also changes the PTP setter and getter: a +2000 request would select compact code +23, and reading that code would return +2333. It verifies unchanged behavior for the other existing values in those ARM routines and copies the resulting image-state byte through two parameter-building slices. Two other routines copy a similarly placed field onward, but their connection to those builders is unproven. A [further overlay probe](analysis/exposure_display_probe.py) found that the first integrated candidate missed a +20 comparison in an on-screen value selector. The corrected `integrated-code23-v2` package is audited offline; its PTP request/readback mismatch is intentional for a control-path experiment, and physical exposure remains untested.

## Reproduce the exact file locally

This repository contains **no Nikon firmware or camera media**. Download the official B700 V1.6 package from [Nikon's Download Center](https://downloadcenter.nikonimglib.com/en/download/fw/440.html), accept Nikon's terms yourself, and extract `B700Update/firmware/firmware.bin`. Nikon labels that firmware **“Reproduction: Not permitted”**; do not redistribute your input or patched output.

The patcher accepts **only** that exact official V1.6 `firmware.bin` (20,854,528 bytes; SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`). It does not accept V1.0, V1.5, another model, or a previously modified image.

```powershell
# From the root of this repository, with Python 3.10+ installed:
python -m b700poc.build --stock "C:\path\to\B700Update\firmware\firmware.bin" --output "build\firmware.bin"

# Equivalent PowerShell wrapper:
.\build-poc.ps1 -OfficialV16Bin "C:\path\to\B700Update\firmware\firmware.bin" -OutputBin "build\firmware.bin"
```

The command checks the official input hash, applies the [four-span patch journal](patches/exposure_descriptor_2333_v16.json), validates all six record sums and the unchanged records, checks the **exact camera-tested output hash**, writes the new file, and reads it back. `build/` and all `*.bin` files are ignored by Git. See [Build and update procedure](docs/BUILD_AND_FLASH.md).

## Check a connected camera (Windows)

```powershell
python -m pip install comtypes
python -m b700poc.verify_windows
```

The verifier reads the firmware version and PTP exposure descriptor. It does not change settings, read media, or print a device serial. A matching descriptor confirms that the POC table is present; it does **not** prove a usable exposure setting.
The live USB research used `comtypes` 1.5.0; `requirements-windows.txt` pins that version.

## Explore further

- [Findings and failed tests](docs/FINDINGS.md)
- [Build and physical update procedure](docs/BUILD_AND_FLASH.md)
- [Risk and recovery limits](docs/RISKS.md)
- [V1.7 package-label probe: menu observation only](docs/VERSION_PROBE.md)
- [Unflashed menu and exposure-control variants](docs/EXPERIMENTAL_PATCHES.md)
- [1280 × 960 / 30 fps video feasibility](docs/VIDEO_OPEN_GATE.md)
- [Prioritized experiment ideas](docs/EXPERIMENT_IDEAS.md)
- [Next experiments](docs/NEXT.md)
- [Sanitized machine-readable evidence](evidence/observations.json)
- [Exact diff audit](evidence/build_audit.json) and [PTP before/after readback](evidence/ptp_readback.json)

To measure your own clip without publishing it, install `ffprobe` and run `python -m b700poc.measure_video <your-video.mp4>`.

For private static analysis, `python -m b700poc.inspect --firmware <your-firmware.bin>` lists record lengths and both exposure-table offsets. Add `--extract-main build/main.payload` to write the decoded ARM image locally. Never commit that extracted image. The optional [Ghidra guide and batch script](ghidra/README.md) use entry-point addresses from [Findings](docs/FINDINGS.md).

The [video-mode scanner](analysis/video_mode_scan.py) reads mode dimensions, two still-unidentified auxiliary fields, descriptors, and capture-configuration categories from that same official local image. Its output does not claim that every internal mode can record.
The [video-path probe](analysis/video_path_probe.py) emulates the recorder's mode-class routine and lists nearby movie-menu resource entries, without claiming a mapping between their IDs. Its [sanitized output](evidence/video_path_probe.json) distinguishes the two internal 720p pairs and lists the three 640 × 480 entries.
The [field-of-view comparison script](analysis/compare_fov.py) measures how much of a local 4:3 still appears in movie frames. Sanitized measurements for the [720/30p pair](evidence/open_gate_baseline.json) and the [640 × 480 pair](evidence/hs480_fov.json) are published without the user's images. The latter covers substantially more of its matched still's vertical scene, but 1280 × 960 / 30 fps remains unproven.
The [capture-configuration matrix reader](analysis/video_config_matrix.py) shows which official parameter row each internal mode selects for a supplied runtime index. Its output identifies further fields that must be resolved before a 1280 × 960 candidate can preserve 4:3 scene coverage at 30 fps.

The container transform was documented for the COOLPIX P610 by the [P610 NativeDNG research project](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools). That project reports a modified P610 firmware tested on one camera. This repository uses an independently written transform implementation and B700-specific patch journal. It does not claim priority or Nikon affiliation.

Code in this repository is MIT-licensed. Nikon's firmware and third-party research remain under their respective owners' terms.
