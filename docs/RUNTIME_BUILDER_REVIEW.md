# Fixed-slot runtime builder review

The review covered `b700poc/runtime_mods.py`, `b700poc/modpack.py`, `analysis/lzss_repack_lab.py` and `analysis/runtime_gui_probe.py`. It examined composition boundaries, declared patch spans, section metadata, fixed compressed allocations, actual packed output and the distinction between software decoding and boot behavior. No camera was accessed.

## Findings reproduced and corrected

Four concrete failures were reproduced with synthetic data and then corrected in the builder:

| Finding | Reproduction | Correction verified |
| --- | --- | --- |
| Unmodified runtime slot was not reserved | A raw-main edit could change `.prog` compressed bytes while `.data` was repacked | All runtime compressed slots are reserved against raw writes, including sections not selected for repacking |
| Runtime layout fields could change beside a repack | A raw journal could modify ROM source/link/flags or RAM destination/expanded-length fields | ROM/RAM descriptors and the complete `.secinfo` block are reserved for typed builder operations |
| Changed-byte merging discarded full-span requirements | Two independently pinned four-byte journals changed different bytes of the same declared span, producing a third combined instruction span | Composition now checks complete desired replacement spans; only identical overlapping results are allowed |
| Catalog and journal domains could disagree | A catalog entry declared `main`, while its journal declared `runtime.data`; the raw path ignored the journal domain | The catalog and journal domains must agree before applying either path |

The tests exercise actual whole-container composition with independent single-feature output pins, rather than only calling a conflict helper. The pure-main path is covered as well as mixed runtime composition. A separate synthetic BSS descriptor verifies that protection extends beyond the two compressed-section descriptor pairs.

The regression command is:

```powershell
python -m pytest -q tests/test_runtime_mods_audit.py
```

Result after the corrections: **7 passed**. Positive controls verify a valid fixed-slot repack, exact preservation of the other slot and unused source tail, and manually encoded literal/overlapping-history codec vectors. These tests contain no Nikon firmware bytes.

## Complete section metadata boundary

The original main payload's native `.secinfo` descriptor is at offset `0x10ac`. It declares linked address `0x000c1000` and length `0x610`. The linked list contains 44 six-word records and their names, from `.dtcm` at offset `0x1000` through `.camdef` at `0x15ec`, whose next pointer is zero. Reserving the entire interval **`[0x1000,0x1610)`** protects the metadata for text, read-only data, runtime data/program, BSS, heap, RTOS memory and all stack records.

| Section | RAM/linked descriptor offset | ROM descriptor offset |
| --- | --- | --- |
| `.text` | `0x10f4` | `0x11f0` |
| `.rodata` | `0x1114` | `0x1214` |
| `.data` | `0x1334` | `0x1238` |
| `.prog` | `0x1354` | `0x125c` |
| `.bss` | `0x1398` | none |

In each six-word record, byte offsets 8, 12, 16 and 20 contain its address, length, flags and linked-record pointer. A fixed-slot repack changes only the selected ROM compressed-length word and bytes inside that original compressed allocation. Its linked RAM destination and expanded length stay unchanged. Ordinary raw code/data patches remain possible outside reserved metadata and compressed slots. Features that intentionally extend text or alter a linked allocation require a separate bounded layout operation and review.

## Independent decoder check on the actual packed build

The corrected Toolbox custom build with SHA-256 `6e4e1bc4ffcc76153132e64f168fe4539475e9357cc5a5c56932f6d80e336fe8` was checked with a separately authored decoder from the [P610 research project's v105 reproduction code](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools/blob/ccba56ce239e546ce6bbd5a23a409c06f26dafa7/native-dng-1.0/v105/reproduction/lzss.py). The reviewed reference file has SHA-256 `fd948ff98675bdc2100157ad405520d170dc85609032383a9236979a8d7a1404`.

That external decoder read the candidate's **actual 1,564,734 packed data bytes** and produced 4,086,852 bytes. Every output byte matched an independent replay of the build's 83 logical data changes onto the exact original expanded data. Each journal's file hash was checked against the build audit before replay. The decoded output SHA-256 was `845d78ad02704ab6d0cbc1c2a8620812596114081116dd1405ebc36ef5a7de8d`.

This is a cross-implementation software decoding result. The named build still contained the earlier `MOVW` exposure core and is a historical codec-check artifact, not the preferred exposure build. The replacement ARM926-compatible core has its own pinned journal and native-call evidence in [Exposure features](EXPOSURE_FEATURES_LAB.md).

## Native loader and hardware-codec limit

The actual B700 `IPL` record is 131,072 bytes, SHA-256 `9c096d2769ce08d59da2ee3e884ceb808ad4c6bc61082ebfe31071de189a3abc`. Its ordinary compressed-section loader begins at IPL-relative address `0x3430`. Helper `0x39c0` reads the ROM descriptor's packed length. The compressed branch uses that length to determine sector transfers and selects a hardware decompression path when source and linked expanded lengths differ.

The call at IPL `0x3540` supplies its decoder wrapper with a source-buffer address, the linked RAM destination and the linked expanded length. Wrapper `0x45e8` programs the decompression peripheral at `0x30140000`. It derives DMA addresses in eight-byte units, writes the low/high halves of the expanded byte count, initializes the dictionary cursor using literal `0xfee`, and starts the engine. Routine `0x467c` waits for completion. These are instruction/data-flow observations, not execution against physical registers.

The codec itself is a hardware peripheral. Executing a loader around a software peripheral model would check descriptor walking and argument delivery, but would still substitute a model for the hardware's handling of a newly generated token stream. No native software decompressor was found in this path. The independent reference decoder, known-answer vectors, full expanded-byte checks and fixed-slot audits support the format and layout; **a modified-runtime build has not yet been booted on this B700**.

## ISA correction discovered during review

The first isolated exposure core used `MOVW #2333` despite testing with an ARMv7-default emulator. Selecting Unicorn's ARM926 CPU model made that old getter fail with an invalid-instruction exception. Main-CPU identity had not been established, so the instruction assumption was unnecessary.

The new [ARMv5-form core](../patches/exposure_core23_armv5_lab_v16.json) uses a PC-relative `LDR` and an aligned local literal. Its generated instruction list is recorded, thirteen complete PTP calls and all256 ordinary/flash inverse routes pass under explicit ARM926, and the old instruction serves as a failing negative control. No hardware ISA identification is inferred from that emulator result.

The software packaging checks described here pass after the fixes. Physical boot, actual menu rendering and exposure/video effects remain separate verification steps.
