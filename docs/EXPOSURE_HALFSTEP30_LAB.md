# Ordinary compensation: ±3 in half steps

This unflashed candidate replaces the thirteen ordinary compensation positions with `−3.0, −2.5, −2.0, −1.5, −1.0, −0.5, 0, +0.5, +1.0, +1.5, +2.0, +2.5, +3.0`. The control code, PTP enumeration/setter/getter, both traced menu commits and actual Nikon ASCII widget use the same scale. It adds no positions and replaces the original one-third-EV choices. These are verified control values; captured-image exposure and camera boot remain untested.

[Source journal](../patches/exposure_halfstep30_lab_v16.json) · [Native probe](../analysis/exposure_halfstep30_lab.py) · [Instruction results](../evidence/exposure_halfstep30_lab.json) · [Build and repack audit](../evidence/exposure_halfstep30_build_lab.json).

The thirteen PTP values are `−3000..+3000` in steps of 500. Their signed compact codes are `−30..+30` in steps of five. For example, a request of `+2500` stores compact code `+25`, selects the corresponding ordinary menu position and formats `+2.5` in the actual widget. Requests such as `+333` or `+1666` are no longer accepted. The firmware's existing order, positive endpoint first, is preserved.

## Coordinated implementation

| Path | Change |
| --- | --- |
| PTP value lists | Both existing thirteen-value arrays replaced; count remains thirteen |
| Setter | Bounded table lookup in the original 172-byte comparison block |
| Ordinary inverse | An 84-byte helper in that same block maps the new codes to their corresponding original positions |
| PTP getter | A 24-byte case prefix calls that inverse and reads the same PTP table as the setter |
| Generic menu commit | Existing separate ordinary compact-code array receives the new twelve nonzero codes |
| Alternate context `0x20` commit | Existing thirteen-entry int32 table receives the same scale |
| Nikon widget | Twelve four-character ASCII labels change in expanded initialized `.data`; native row count, indices and glyph fields are preserved |

The generated setter occupies 76 bytes; the inverse occupies another 84. Their remaining twelve bytes are NOP padding. No code or data section is extended, and this feature does not consume the Fn prototype's append allocations. Every new instruction uses an A32 form tested under explicit ARM926 emulation.

The ordinary inverse enters the unchanged shared inverse body using the stock compact code for the corresponding position. It also restores the original state-pointer register. This preserves the original position's condition flags, including zero. It reads the separate stock flash compact-code array without changing it. An unchanged twelve-byte journal contract protects that read dependency against a conflicting future flash-scale modification.

The native flash entry, flash code array and flash text resources remain stock. All 256 flash inverse outputs and condition flags match the original; all thirteen complete flash menu commits and their condition flags also match. The older raw-main text/overlay candidates are not used.

## Retained settings

Retained compact codes and cached positions are not migrated. Old off-grid codes such as ±3, ±7, ±13 and ±17 yield the zero position and zero PTP report while the underlying byte is unchanged. Old codes that also belong to the new grid, such as ±10 and ±20, map to their new corresponding positions. The ordinary compensation must start at zero before any separately authorized physical trial; a retained nonzero state cannot be interpreted reliably merely from its displayed position.

This feature replaces the symmetric ±2.3 control/widget components and their alternate-commit companion. Their journals touch the same spans and must not be stacked with this scale.

## Verification

The probe executes complete native PTP setter/getter calls for every canonical value, complete generic menu commits, the selected alternate commit branch including its actual 52-byte copy, and the actual Nikon widget formatter. The descriptor probe runs its selected native case and real 52-byte table copy. It does not claim the surrounding descriptor dispatcher or subsequent alternate-commit persistence path.

The setter executes all 65,536 signed-16 inputs: thirteen are accepted; 65,523 are rejected without writing the compensation byte. Complete calls also test invalid requests and the original signed-16 extension of larger input words. All 256 retained byte values are checked through the complete PTP getter and ordinary inverse, alongside the flash regressions described above. Complete PTP calls restore their saved registers and stack. The scan finds no external direct branch into either replaced internal block; indirect entries are not ruled out by that scan.

The compositor accepts the multi-domain source journal, repacks the widget changes in the original compressed data slot and preserves the other five firmware records. A separately authored decoder also expands the actual new compressed bytes to the intended data. All thirteen PTP, commit and formatted-widget cases are then rerun on the bytes read from the built image. This verifies the offline result, not the hardware decoder or boot.

Pinned output SHA-256: `ed73dd5180514623c65847fb29cf51eada91d0d8ca8d3dce457018cce7ebafe3`. The journal changes 243 main bytes and 18 expanded-data bytes before recompression. No firmware image is published.

```powershell
python analysis/exposure_halfstep30_lab.py --main build/main.payload --exhaustive --json build/exposure-halfstep30.json
```

No measured +3 EV exposure, sensor readout change or capture-pipeline limit follows from these tests. The separate 61-coefficient consumer experiment does not establish a global exposure boundary.
