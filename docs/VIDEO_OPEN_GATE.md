# 1280 × 960 at 30 fps: feasibility notes

The target is a **4:3, 1280 × 960, approximately 30 fps** H.264 movie with more vertical scene coverage than the stock 1280 × 720 mode at the same zoom. A 4:3 file alone would not prove a wider sensor readout: the firmware might stretch or resample the existing 16:9 crop. Both output metadata and field of view need checking.

## What is established

- Nikon's [B700 reference manual](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=164) lists normal 720/30p and 720/25p at **1280 × 720, 16:9**. Its only documented 4:3 movie is **HS 640 × 480**, a slow-motion option. The same manual says electronic movie VR narrows the angle of view; turning it off is a useful stock baseline before any firmware experiment.
- Four 34-entry tables in official V1.6 `main.payload` supply two auxiliary parameters plus width and height to selectors near `0x004f80dc` and `0x004f813c`. The recorder setup near `0x003fc200` calls these selectors. Reproduce the table read with [video_mode_scan.py](../analysis/video_mode_scan.py) and your own locally decoded official image.
- The dimension tables contain **four 1280 × 720 entries** (mode IDs 13, 14, 23, 24), **one 1024 × 768 entry** (ID 6), and several 640 × 480 entries. They contain **no 1280 × 960 entry**. The auxiliary fields are not established frame rates or bitrates. The 1024 × 768 entry is an internal 4:3 geometry, not proof of a selectable recording mode.
- A separate 34 × 12-byte descriptor table at execution address `0x00c87b18` groups those same mode IDs. The scanner exports each descriptor for comparison. The 1280 × 720 entries form two pairs (13/14 and 23/24); the pairs have different auxiliary and descriptor fields. Mode 6 (1024 × 768) belongs to a different descriptor group, so routing it to normal-speed recording is not a simple menu selection. Which 720p pair implements 30/25p versus 60/50p is still unverified.
- Recorder initialization near `0x00404a00` has a specific branch for **1280 × 720** and other recognized geometries, but no corresponding **1280 × 960** branch. With only a height-table edit, that routine would take its generic branch for 1280 × 960. Validation near `0x004f89d8` and the sensor-window path also need tracing. A single table edit is therefore not a defensible open-gate patch.
- On this B700 running official V1.6, a new stock **1280 × 720, 30000/1001 fps** clip was compared with a 4:3 RAW still made immediately beforehand from approximately the same camera position and zoom. [The source-only FOV comparison script](../analysis/compare_fov.py) used frames at 1, 2, 3 and 4 seconds, with 551–606 inlier features per frame. The movie covered **97.0–97.7% of the still's horizontal field** and **72.8–73.4% of its vertical field**. These are approximate image-alignment measurements; the source media remain private. [Sanitized measurements](../evidence/open_gate_baseline.json) are published.

At unchanged horizontal coverage, extending the output from 720 to 960 lines would need about **one third more vertical scene coverage** to meet the goal. Output dimensions alone cannot establish that coverage.

## Test sequence

1. **Completed baseline:** measure stock field of view with a 4:3 still and a 720/30p clip from approximately the same camera position and zoom. The reported clip and four early frames provide the reference above. Electronic VR was requested Off but is not independently readable from these media.
2. Map the four 1280 × 720 mode IDs to the actual 30/25/60/50p menu choices, then trace their sensor readout window, resize path, encoder dimensions, container metadata, and frame-rate/timebase source. This will show which fields must change together.
3. Check whether the 1024 × 768 internal mode can reach a normal-speed recording path. It may be a useful 4:3 intermediate, but its table entry alone does not establish that.
4. Only after the complete path is identified, build a hash-gated offline candidate and verify every changed byte. Physical validation would require a 1280 × 960 file at the expected frame rate **and** increased vertical field of view, with no stretched image.

The exposure `ptp-remap` variant remains a narrower potential functional test. A menu-label candidate is a simpler visual update test, but would not change capture behavior. Neither is evidence that the sensor can deliver 1280 × 960 at 30 fps.
