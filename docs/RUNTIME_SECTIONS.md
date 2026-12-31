# Initialized RAM sections and Nikon resources

The official B700 V1.6 main payload contains compressed initialized data and a small runtime program, in addition to the directly mapped text and read-only data. Their source and destination descriptors are part of the main image. The [bounded extractor](../analysis/runtime_sections.py) verifies those descriptors and exact source/output hashes.

| Section | Source offset in main payload | Compressed bytes | Linked RAM base | Expanded bytes |
| --- | --- | ---: | --- | ---: |
| `.ROM.data` → `.data` | `0xc2b800` | 1,605,581 | `0xc0ceb800` | 4,086,852 |
| `.ROM.prog` → `.prog` | `0xdb3800` | 41,060 | `0xc10d1800` | 63,232 |

The expanded data contains the Nikon language-resource tables and the actual Fn-assignment records. Texts for Fn, Peaking and Exposure bracketing that were absent from the directly mapped image appear here. The runtime program covers the target `0xc10e0380` of a veneer used by the display-context lookup. These sections change the interpretation of earlier string searches and unknown-code targets; their existence does not establish a working custom menu or a sensor configuration.

The ordinary compression uses a zero-initialized 4096-byte dictionary, initial cursor `0xfee`, LSB-first token flags and 3–18-byte matches. The decoder checks token bounds, declared expanded lengths, the native trailing byte and exact expanded SHA-256 values. The parameters were also documented by the [P610 research project](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools); this repository's decoder and encoder were written independently.

## Extract your own sections locally

```powershell
python analysis/runtime_sections.py --main "build\main.payload" --json "build\runtime-sections.json"
python analysis/runtime_sections.py --main "build\main.payload" --extract-dir "build\runtime"
```

Extraction is explicit and refuses existing output files. The expanded files are Nikon-derived material and stay local. The repository publishes metadata and code rather than these resource or program images.

## Independent recompression

The [encoder experiment](../analysis/lzss_repack_lab.py) round-tripped both unmodified sections through a separately written bounded greedy encoder. The program compressed to 41,034 bytes; initialized data compressed to 1,564,716 bytes. Both fit inside their original compressed allocations, and decompression reproduced every original expanded byte. [Fit and hash evidence](../evidence/runtime_repack_fit_lab.json).

```powershell
python analysis/lzss_repack_lab.py --main "build\main.payload" --json "build\runtime-repack-fit.json"
```

This establishes room for source-derived resource experiments while keeping section placement fixed. It does not establish boot safety. A modified-resource image also needs its intended logical edits checked, the compressed length updated, record sums validated and the actual packed result expanded again before testing its native consumers.

## Updated interpretation of GUI experiments

Earlier raw-main labels were not enough to identify the active Nikon controls. Runtime inspection found a distinct ordinary exposure widget and shared flash-control code. The corrected exposure-control experiment isolates the ordinary inverse mapping so that the flash mapping stays unchanged. Historical candidate hashes remain reproducible, but their earlier GUI interpretation has been superseded.

The native language-resource getter at `0x00678674` reads the language table rooted at `0xc0d6d838`. English resources include firmware version ID `0x217`, the last Auto-off choice ID `0x256` and Fn button ID `0x320`. The [native resource probe](../analysis/menu_runtime_ui_lab.py) executes that getter against the caller's expanded data, including an explicitly supplied candidate-data image. A returned text is still distinct from a rendered camera screen. [Native getter and Fn-table evidence](../evidence/menu_mods_runtime_ui.json).
