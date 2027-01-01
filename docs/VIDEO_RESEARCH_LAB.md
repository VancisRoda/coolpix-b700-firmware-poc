# Video lab: a traced bitrate candidate and remaining geometry work

The new `video-rate95-lab` experiment changes a **traced nominal-rate branch** in
official B700 V1.6 from 76,000 to 95,000 kbit/s. It is an offline candidate. It has
not been placed on an SD card, installed, or used to record a clip. Its name
describes the nominal input, not a promised file bitrate.

The original B700 records 3840 × 2160 at 30p or 25p and 1280 × 720 in its HD
options. Nikon's [B700 specifications](https://www.nikonusa.com/p/coolpix-b700/26510)
and [movie-menu reference](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=164)
establish those stock formats. The links establish the camera's documented
capabilities; the addresses and rate behavior below come from local ARM
instruction tests against the exact official V1.6 image.

## Rate path established offline

The executable probe is
[`analysis/video_bitrate_lab.py`](../analysis/video_bitrate_lab.py). It accepts
only the official decoded main-payload SHA-256 and runs original ARM instructions
in Unicorn. It compares the original image with a copy that changes one four-byte
literal at execution address `0x0014ab18`, decoded offset `0x8ab18`. Only two of
those four bytes differ.

| Step | Evidence from the local image |
| --- | --- |
| Movie-format code | `0x00148dc0` derives a format code from synthetic stock state. A standard selection byte of 8 produces code 0. |
| Geometry association | The code-to-preset table at `0x0074699c` gives preset `0xc2` for code 0. Running the geometry case at `0x00404a00` gives `0xc2` for 3840 × 2160, `0x3f` for 1280 × 720, and generic preset 1 for 1280 × 960. |
| Nominal rate | `0x0014a694` uses the 76,000 literal on one code-0 path and an immediate 64,000 on an alternate path. The only aligned PC-relative ARM load of the changed literal is at `0x0014a7a4`. |
| Rate adjustment | `0x0014a7ac` wraps the nominal selector. Its rate-adjustment state is set to 100 in the probe, taking the unchanged-rate branch. Values below 100 are not tested. |
| Normal initialization | The original instructions at `0x001aacd8`–`0x001aace4`, including the wrapper call through `0x001cad50`, write the selected rate into input offset `0xcc`. |
| Recorder state | Instructions at `0x00402e20` and `0x00402e24` copy input offset `0xcc` into recorder-state offset `0x30`. |
| Mux estimate | The slice at `0x00402b10`–`0x00402b2c` multiplies that rate by 1000 and divides by 8, writing bytes/s to another state structure. |
| Encoder parameter | Instructions at `0x003fd8e4` and `0x003fd8e8` copy recorder offset `0x30` to encoder-parameter offset `0x08`. |
| 4K encoder handoff | The original prefix of `0x005ce6cc` reduces the rate to 96% when its width field is 3840, before calling `0x005cea20`. The probe stops at that call and records the argument. |

The result is more specific than finding a number resembling a bitrate: the
same changed value reaches the recorder estimate and the encoder parameter.
The linked slices use synthetic pointers and timebase fields. They are not an
uninterrupted recording-session trace and do not establish every caller,
downstream clamp, buffer allocation, sensor constraint, or final rate-control
behavior.

## Differential results

The [sanitized probe report](../evidence/video_bitrate_lab.json) covers 56 nominal
selector cases: seven standard selection bytes, two region-flag values, two
caller arguments, and both outcomes of a stubbed scene-mode predicate. Among
these cases, only those that load the 76,000 literal change. The alternate
64,000 branch remains unchanged. A scene-predicate result of 1 forces the
76,000 path even with the other region-flag value, so the patch is **not claimed
to affect only one named frame-rate menu choice**. The exact state-to-UI mapping
and which predicate outcome occurs during a particular clip remain unmeasured.

| Synthetic code-0 pipeline, adjustment field 100 | Original | Proposed |
| --- | ---: | ---: |
| Nominal branch input | 76,000 kbit/s | 95,000 kbit/s |
| Mux video-rate estimate | 9,500,000 bytes/s | 11,875,000 bytes/s |
| Argument reaching encoder rate setter after the 4K 96% step | 72,960 kbit/s | 91,200 kbit/s |
| Alternate nominal branch input | 64,000 kbit/s | 64,000 kbit/s |
| Alternate encoder handoff after the same step | 61,440 kbit/s | 61,440 kbit/s |

Thus the proposed input and the traced 4K handoff both rise 25% on the changed
branch. A reported 95 Mb/s input does not imply a 95 Mb/s recorded video. The
earlier measured 74.7035 Mb/s stock clip is a single variable-bitrate sample;
neither its mean nor the nominal constant is a guaranteed rate for another
scene. The sensor geometry, codec buffers, recording duration and thermal
behavior are unchanged by this journal.

## Reproducible candidate

The source-only [journal](../patches/video_rate95_lab_v16.json) is pinned to
official V1.6 input SHA-256
`668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`.
The resulting private update file is 20,854,528 bytes with SHA-256
`7207391e3bbdbf68e7715081dd9743603e7087bbe6f9eceb4d501e7e4ecddc9b`.
The [independent builder audit](../evidence/video_rate95_audit_lab.json) verifies
two changed main-payload bytes, six valid record sums, unchanged remaining five
records and a byte-identical container round trip. Packaging checks do not
establish update safety or recording stability.

After extracting your exact official main payload, reproduce the instruction
tests locally:

```powershell
python analysis/video_bitrate_lab.py --main build/main.payload --json build/video-rate-probe.json
```

The probe itself writes only the optional JSON report. It does not create a
firmware update, access USB, or select a card.

A future physical test needs the exact candidate hash, a normal boot, and
matched moving-scene clips before and after the change. Check H.264 packet
payload rates, frame count, timestamps, decoder errors, sustained recording,
and the original dimensions and frame rate. The still-booting official V1.6
reinstall seen earlier is not recovery from a failed boot.

## 1280 × 960 and recording duration

The new geometry probe directly confirms a remaining obstacle for open gate:
1280 × 960 receives generic preset 1 in the recorder helper, whereas stock
1280 × 720 receives preset `0x3f`. The existing mode-dimension tables and runtime
override path still need a crosswalk to the active movie option. The format code
used by the bitrate selector is not automatically the 34-entry sensor-mode ID.
No dimensions-only open-gate journal is offered here.

The relocated `.prog` section subsequently resolved the context-provider code
that had been missing from the flat main-image analysis. Its normal flash
veneer `0x004f4dd4` jumps to `0xc10e0380`; that routine finds a context in a small
registry. The flash initializer `0x004f4dd0` jumps to `0xc10e0050`, which
registers context IDs 0 and 16 using records from initialized `.data`. Their
names are **`JDI_30_92RGBW_LCD`** and **`CFM_02_VGA_EVF`**. These are
display-associated contexts, not established sensor readout configurations.
This corrects the earlier interpretation of that particular context path as a
potential sensor configuration source.

[`video_runtime_context_lab.py`](../analysis/video_runtime_context_lab.py)
loads the exact main image and the exact expanded `.data` and `.prog` sections,
runs this original initializer, then runs the actual width/height and
output-configuration selectors. No helper is stubbed in this probe. The
[sanitized report](../evidence/video_runtime_context_lab.json) identifies context
0 at `0xc10d12c8` and context 16 at `0xc10d138c`, and records the two phases of
each selected configuration. This is library initialization, not a full camera
boot or the state during an observed recording.

One useful result is that internal mode 6, whose static table says 1024 × 768,
returns **640 × 480** after this context initialization. It takes the override
path. All four tested 720p modes still return 1280 × 720. This directly shows
why the static 1024 × 768 entry cannot be treated as an existing recording mode.
The remaining work is to identify the sensor readout window and timebase in a
different path, and establish how the recorded stream obtains its input. A
difference between these LCD/EVF configuration rows must not be presented as a
sensor-level obstacle to 1280 × 960 recording.

```powershell
python analysis/video_runtime_context_lab.py --main build/main.payload --data build/data.expanded --prog build/prog.expanded --json build/video-context-probe.json
```

An aligned literal 1799 was also inspected as a possible recording-limit lead.
Its consumer at `0x004416f0` clamps a signed numeric input between -700 and 1799
and runs an exponent-style table calculation. That does not establish a
29:59 recording timer. Its value was left unchanged. Recording-duration work
must identify the stop-condition producer and consumer instead of patching an
unrelated matching number. A later trace identified a different, defensible
duration-selector experiment, described below.

## Default duration-cap experiment: 1740 to 3600 seconds

Nikon's [recording-time reference](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=110)
documents separate file-size, recording-time, and temperature constraints. The
stock movie-length selector at `0x0014a85c` returns a default of **1740 seconds**
from a literal at `0x0014ab30`. This matches 29 minutes. A special high-speed
path instead selects a halfword table, returning 10, 435 and 870 for format
codes 9, 10 and 11. The 435- and 870-second values also match Nikon's
[slow-motion limits](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=165).
Code 12 uses the shared default, including the documented fast-motion option.

The caller ending at `0x0014a9c0` applies this selector through a minimum
comparison at `0x00492290`, limiting an estimated recording duration. The
record-start preparation routine at `0x0014a9cc` calls the same selector at
`0x0014ab70` and `0x0014abb4`; its path prepares a frame-count field before
calling the recording configuration function `0x00404234`. The complete
recording stop path has not been emulated.

The isolated `video-defaultcap3600-lab` journal changes this shared default to
3600 seconds. It leaves the special HS table unchanged, but **also changes the
default used by HS code 12 and other states that bypass that table**. This is
not described as a normal-speed-only patch or a complete one-hour recording
unlock. It does not remove the 4 GB limit, temperature stops, capacity limits,
or another downstream timer. On a high-bitrate movie, the file-size limit may
arrive long before either duration value.

[`video_record_limit_lab.py`](../analysis/video_record_limit_lab.py) tests 30
synthetic selector states and 13 minimum-comparison boundaries per state for
both images, for 780 consumer checks. The [sanitized results](../evidence/video_record_limit_lab.json)
confirm unchanged 10/435/870 special-table values and 1740 → 3600 changes on
the shared default paths. For example, a duration estimate of 2000 is limited
to 1740 by the original consumer and remains 2000 with this candidate; an
estimate of 4000 becomes 3600. No long recording has been performed.

The [source-only journal](../patches/video_defaultcap3600_lab_v16.json) yields
SHA-256 `08512c56d30f3b29b3ead84070fb371c1da4901b6e25fcf2a26782477bb03d05`
from exact official V1.6. Its [builder audit](../evidence/video_defaultcap3600_audit_lab.json)
checks two changed payload bytes, valid record sums, unchanged other records,
and a round trip. This candidate remains separate from the bitrate experiment.

```powershell
python analysis/video_record_limit_lab.py --main build/main.payload --json build/video-duration-probe.json
```

The [semantic map](../evidence/video_semantic_atlas_lab.json) lists these focused
function roles and their evidence level. No decompiled Nikon code or camera
media is included.

## 1280 × 960 encoded-output diagnostic

A third isolated candidate now coordinates a movie-format selection with an
existing recorder geometry preset. It requests **1280 × 960 output** while
preserving the tested 30p rate code. It is an encoding-path diagnostic, not an
achieved open-gate feature: the traced source rectangle can remain 1280 × 720
and be scaled vertically to the new output. A captured 4:3 file would still
need a matched field-of-view comparison before establishing the user's goal.

The [journal](../patches/video_encoding960_lab_v16.json) changes three spans:

1. At decoded offset `0x6869a1`, movie-format code 5 selects preset 203 instead
   of preset 63. The actual setter slice at `0x0014a5e4` writes that selected
   preset into both normal recording-profile state fields.
2. At decoded offset `0x3427c8`, the preset-203 width instruction changes from
   1440 to 1280.
3. At decoded offset `0x3427cc`, the preset-203 height instruction changes from
   copying the width to loading 960. The complete recorder geometry decoder
   at `0x00402718` then produces 1280 × 960 for that preset.

This repurposes an internal 1440 × 1440 preset. It changes that preset wherever
else it is used; the probe does not claim that all possible internal callers
are unaffected. The seven tested stock movie-selection states preserve their
previous geometry except selection 2, which derives format code 5. A native
menu label or an on-camera selection crosswalk has not been added by this
candidate.

[`video_geometry_960_lab.py`](../analysis/video_geometry_960_lab.py) decodes and
executes the **actual pinned candidate file** when given `--candidate`.
The [sanitized result](../evidence/video_geometry_960_lab.json) checks these
specific paths:

| Executed path | Original | Proposed |
| --- | --- | --- |
| Movie-format profile selection | Preset 63 | Preset 203 |
| Complete recorder geometry decoder | 1280 × 720 | 1280 × 960 |
| Frame descriptor at `0x003fd13c` | 1280 × 720 | 1280 × 960 |
| Four frame-layout entries from `0x003f6d6c` | Each 1280 × 720, no horizontal padding | Each 1280 × 960, no horizontal padding |
| Stock rate-code conversion | Code 1 → scaled value 2997 | Identical |
| Crop helper, mode 23 and capability flag 1 | Source 1280 × 720 → destination 1280 × 720 | Source 1280 × 720 → destination 1280 × 960 |

The signal builder at `0x003fc200` and the original geometry-bounds prefix of
`0x004f89d8` are also executed for modes 13, 14, 23 and 24, with two explicit
capability-query outcomes, on both images. All sixteen cases pass the original
prefix's dimension and scaling checks; each source rectangle stays within its
source frame. The model supplies a zero value for output-status register
`0x30190004` and synthetic service/image-state pointers. The capability query
at `0x000ce0e0` is the stated stub input. No physical sensor or register write
occurs. The full scaler register setup is not emulated.

Matching frame-layout dimensions establish propagation of the new request;
they do **not** establish the capacity of the live pixel pool. Actual pixel
allocation, complete encode/decode stability, timestamps, image proportions,
and a normal camera boot remain unverified. The tested rate-code conversion
also does not prove the timestamps of a file that has not been recorded.

The candidate has SHA-256
`d703cb2b9add029746aa479cf5e0a8642c65cbf5fb4496770313b6778fa6da44`.
Its [builder audit](../evidence/video_encoding960_audit_lab.json) finds six
changed main-payload bytes, six valid record sums, unchanged other five
records and an exact container round trip. It remains separate from the
bitrate and duration candidates and has not been installed.

```powershell
python analysis/video_geometry_960_lab.py --main build/main.payload --data build/data.expanded --prog build/prog.expanded --candidate build/encoding960.bin --json build/encoding960-probe.json
```

The useful next physical observation would be whether a short file is encoded
as 1280 × 960 at the expected frame rate, without decoder errors. That would
verify the recording path. Achieving greater vertical scene coverage still
requires tracing and changing the recorded stream's upstream input window.

## Passive geometry observation hook

[`video_signal_snapshot_lab.py`](../analysis/video_signal_snapshot_lab.py)
contains 164 bytes of original ARM code that can observe the signal descriptor
already built by `0x003fc200`. The stock call at `0x003fc384` passes that
descriptor in R0 to native validator `0x004f89d8`. The observer copies only
ten named geometry halfwords and the current mode into an owned 32-byte
record, then tail-calls the same native validator. It does not change the
descriptor or request a new sensor configuration.

The copied fields are requested output size, crop destination size, source
frame size, source window size, source window offset, and current mode. An
even, nonzero sequence identifies a completed snapshot; an odd sequence marks
a write in progress. A future UI reader should copy the fields between two
equal, even sequence reads. The owner must allocate and zero the record
before attaching the observer.

The [offline evidence](../evidence/video_signal_snapshot_lab.json) executes
the original builder with this observer for sixteen combinations of geometry,
mode and capability input. R0–R12, SP, LR and CPSR at native-validator entry
match the unobserved execution, and the descriptor is byte-identical. Every
observer write stays within the named 26 bytes; guard bytes and the reserved
record tail remain unchanged. The builder's stated capability and output
status inputs remain explicit emulator inputs, as in the geometry experiment.

This module is an integration prototype. Its code and snapshot addresses are
synthetic allocations in the emulator. An installable journal still needs a
verified reachable executable allocation and owned initialized writable RAM.
A single ARM branch from the flash callsite cannot reach the relocated
`0xc10d....` program region. No unused flash space, allocation or veneer is
assumed by this prototype. A menu view and SD-file writer are not implemented.

The useful diagnostic would be to display the actual recorded stream's
requested and source geometry on the camera before changing its upstream
window. Those dimensions would still need a physical photo/video comparison
to establish scene coverage.

```powershell
python analysis/video_signal_snapshot_lab.py --main build/main.payload --data build/data.expanded --prog build/prog.expanded --json build/video-snapshot-probe.json
```

## Camera-name dictionary is not a getter contract

The source contains names `CamSrCcdInfo`, `CamPhotosensorControl` and
`CamPhotosensorSignal` with IDs `0x102`, `0x163` and `0x164` in 24-byte
dictionary entries. Their containing structures form a typed XML command
dictionary under `sxc`, with `Execute`, `Set` and `Get` wrappers. That proves
the names and dictionary IDs. The narrow
[`video_camera_dictionary_lab.py`](../analysis/video_camera_dictionary_lab.py)
scanner reproduces those locations and wrapper links in the
[dictionary evidence](../evidence/video_camera_dictionary_lab.json).
It does not prove a native callable getter,
its argument layout, returned size, or that “Photosensor” means the imaging
sensor rather than another optical sensor. No camera query or serializer is
built from those names alone. The console command named `getprop` is an
unrelated RTOS statistics interface.
