# Appended code and initialized data

`b700poc/layout_extensions.py` allocates new feature content after the original `.text` or `.data` end. It verifies the exact official V1.6 `.secinfo` fingerprint and all 44 linked section records before changing lengths. Ordinary code patches and logical resource changes supplied by the caller remain intact.

| Section | Original linked end | Next fixed section | Available bytes |
| --- | --- | --- | ---: |
| `.text` | `0x00700b9c` | `.rodata` at `0x00701000` | 1,124 |
| `.data` | `0xc10d1444` | `.prog` at `0xc10d1800` | 956 |

The caller supplies all allocations in one pass. Each allocation names a section, a byte offset relative to its original end, new bytes and an owner. Text offsets and sizes must be multiples of four. Identical overlapping bytes can be shared; conflicting bytes fail. Gaps between declared allocations become zero. A second application fails because the metadata no longer describes the original layout.

Text appends occupy verified zero padding in the existing main payload. Both `.text` length fields change: RAM descriptor field `0x1100` and ROM descriptor field `0x11fc`. The following section remains at its original address. Data appends extend the expanded initialized data and its RAM length field `0x1340`; the runtime repacker must then compress the result and update its packed length. The helper leaves that packed length untouched.

The returned report identifies every owned main range, modified runtime section, allocation hash, gap and expanded length. An independent preservation check compares all main bytes outside the reported ranges and all unallocated runtime sections. The original initialized-data prefix, including resource edits already composed by the caller, remains byte-identical.

The IPL loader at `0x3444..0x3454` computes `(ROM length + 511) >> 9` for source transfer. Reports therefore record a 512-byte source-transfer unit and whether extending text adds a rounded transfer unit. This establishes the loader's arithmetic; physical NAND page geometry remains unverified. Both the 112-byte and 312-byte synthetic text cases add one transfer unit and remain before the fixed `.ROM.rodata` source. The helper does not claim camera boot validation.

Validation: seven synthetic tests cover both length fields, ownership ranges, existing logical edits, exact bounds, zero padding, overlaps, malformed plans, descriptor cycles and ROM-to-RAM links. An optional eighth test reads the caller's official payload through `B700_MAIN_PAYLOAD` and checks the real layout without writing firmware. [The recorded audit](../evidence/layout_extension_official_audit.json) also checks synthetic 112/180-byte and 312/612-byte text/data pairs, resolves the actual Fn AEB journal's 312/612-byte allocations and rehashes the source file to confirm it was unchanged. That Fn case ends text at `0x00700cd4` and data at `0xc10d16a8`, leaving 812 and 344 bytes respectively before the next fixed sections.

```powershell
python -m unittest tests.test_layout_extensions
```

These checks validate allocation and metadata behavior. Feature behavior, recompression, the hardware decoder and boot require their own evidence.
