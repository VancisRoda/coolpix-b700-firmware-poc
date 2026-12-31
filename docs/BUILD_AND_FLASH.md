# Build and update procedure

## Scope

The supplied patch is bound to **official COOLPIX B700 V1.6**. The modified update was installed from **B700 V1.0**. A booting B700 then accepted a same-version reinstall of the exact official V1.6 image, restoring the stock PTP descriptor. Downgrade and recovery after a failed boot remain unverified.

## Build

1. Get the V1.6 updater from [Nikon](https://downloadcenter.nikonimglib.com/en/download/fw/440.html). Extract `B700Update/firmware/firmware.bin` using Nikon's instructions.
2. Check the input SHA-256. It must be `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6` (20,854,528 bytes).
3. From the repository root, run `python -m b700poc.build --stock <official-firmware.bin> --output build/firmware.bin` or the PowerShell wrapper in the README.
4. Check that `build/firmware.audit.json` reports eight changed main-payload bytes, six valid record sums, unchanged remaining records, and output SHA-256 `e624eedc951b9b6664cbd385349aad4f5fdf13be8333ee0e952c0ebabb82f9ef`.

The default patcher refuses a wrong input hash, a changed expected byte, overlapping entries, an existing output file, or any candidate that differs from the image used in the first physical test. It never sends a command to the camera. Other pinned variants require `--experimental` and are documented in [Experimental patches](EXPERIMENTAL_PATCHES.md). The `ptp-remap` variant was also installed and tested separately; the remaining variants have only offline evidence.

## Physical update — experimental, high consequence

Read [Risks](RISKS.md) before considering this. Nikon's [official update instructions](https://downloadcenter.nikonimglib.com/en/download/fw/440.html) describe the SD-card route. The observed experiment used a camera-formatted SD card, a card reader, and the following layout at the card root:

```text
SD card/
└── firmware/
    └── firmware.bin  ← the exact locally built candidate
```

Use a fully charged battery or appropriate stable power. Verify the card and output hash **after copying**. Safely eject the card. Insert it in the powered-off B700, then open **Menu → Setup → Firmware version** and follow the camera's prompts. The observed unit offered **V1.0 → V1.6**. Do not interrupt power, remove the battery or card, or operate other controls while updating. When the camera says the update has finished and asks to be turned off, follow that prompt.

After reboot, check that the camera starts, reports V1.6, and responds to ordinary controls. Remove the update file from the card before returning it to regular use. On Windows, `python -m b700poc.verify_windows` can read the descriptor if the camera enumerates as a WPD device. In the observed experiment, the camera menu still ended at +2.0 EV despite the changed descriptor.

If the updater rejects the image or the camera behaves abnormally, record the exact message and stop. A same-version official reinstall worked on one booting B700; it is not a recovery procedure for a camera that cannot start or reach its update menu.
