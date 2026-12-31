# V1.7 label probe — menu observation only

This experiment tested where the B700 update menu gets the version it displays. It did **not** create V1.7 firmware and it was **not installed**.

Starting from Nikon's exact official B700 V1.6 `firmware.bin` (SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`), the probe changed `VER=F598F-160` to `VER=F598F-170` in all six 256-byte container headers. In the five headers with `DVR=1.60`, it changed that field to `DVR=1.70`. Every firmware payload remained byte-identical to official V1.6, including its internal V1.6 build string. All six declared payload sums remained valid. The resulting local probe had SHA-256 `eabe8be687b190895f9cfa223669a6aee0e3df2ddf82d463f50945ac58ef9430`.

The probe was copied to `firmware/firmware.bin` on the identified B700 SD card and read back with that hash. With the card in the camera, the owner reported that the update screen displayed **“Ver. 1.7”**. The update was **not confirmed**. The probe was subsequently replaced on the SD card with the exact official V1.6 file and that card was read back and safely ejected. The camera remained on official V1.6 throughout this experiment.

The observation establishes that the menu reads the advertised version from package metadata. It says nothing about whether a nominal V1.7 image would finish installing or boot. A booting B700 already accepted an official **V1.6 → V1.6** reinstall, so raising the version label is unnecessary for the tested same-version update path.

To reproduce the exact probe locally for **menu inspection only**:

```powershell
python -m b700poc.version_probe --stock "C:\path\to\B700Update\firmware\firmware.bin" --output "build\v17-label-probe.bin"
```

The command checks the official input hash, verifies unchanged payloads and checksums, pins the exact output hash, and reads the output back. No Nikon binary is included in this repository. **Do not install the probe:** its V1.7 headers disagree with the V1.6 firmware content.
