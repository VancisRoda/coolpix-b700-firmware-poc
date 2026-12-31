# Candidate changes, ordered by what can be verified

| Candidate | Evidence in this B700 | Next decisive observation | Current status |
| --- | --- | --- | --- |
| Exposure PTP remap within the supported range | The stock setter, getter and control-index routines were emulated from official ARM code. The `ptp-remap` candidate changes one setter instruction; +1666 would select the existing +20 code. | PTP readback plus matched captures on a camera whose owner chooses to install it. | Built offline; no functional claim. Narrowest current control-path test. |
| Visible English setup label | A same-length `Firmware POC v16` replacement has a hash-gated patch journal and was recognized on the update screen. | Inspect the English Setup menu after installation. | Built offline; confirms a visible resource change if successful, not a capture feature. |
| Exposure above +2 EV | The +23 setter candidate writes the proposed code in emulation, but the stock PTP getter lacks a corresponding value and the interface-index routine maps +23 to the zero position. | Coordinate setter, getter, control-index, displayed value and downstream image path; then measure exposure in images. | Current one-instruction candidate is incomplete. |
| 4:3 movie using an existing geometry | The official firmware has 1024 × 768 in one internal mode table; Nikon documents HS 640 × 480 as a 4:3 movie. The 1024 × 768 entry uses capture-configuration category 0; all four 720p entries use category 2. | Establish whether a 4:3 geometry can reach normal-speed capture and which sensor window it uses. | Research lead; no patch. |
| 1280 × 960 at 30 fps | Stock 720p footage covers about 97% of still width but 73% of still height. No 1280 × 960 mode-table entry or specific recorder branch was found. | Trace and coordinate sensor readout, resize, recorder mode, H.264 geometry, timebase and menu selection; verify wider vertical field of view. | Main video goal; no patch yet. |
| Higher 4K bitrate | A 4K sample measured 74.7035 Mb/s H.264 video payload. No encoder-rate source has been proven in V1.6. | Trace the rate-control parameter to the encoder, then compare matched moving clips. | Research lead; no patch. |

The stock **Electronic VR Off** setting deserves a baseline comparison because Nikon says electronic movie VR narrows the angle of view. It is already available in the camera menu and does not require firmware work. Changing a movie label or MP4 dimensions without gaining vertical scene coverage would not satisfy the 4:3 goal.

As a lateral research lead, the [YI M1 firmware-tools project](https://github.com/protyposis/yi-mirrorless-firmware-tools) reports `EV9x_DevEnv` and wireless-module strings resembling those found in the B700 image. Its README lists bitrate and new movie modes as **potential** hacks; it does not provide a tested B700 patch or sensor configuration. We can compare architectural clues, but model-specific addresses and camera behavior must be derived from the B700 itself.

The source-only tools, patch journals and evidence for these leads are linked from [the repository overview](../README.md). No unflashed candidate is described as a working feature.
