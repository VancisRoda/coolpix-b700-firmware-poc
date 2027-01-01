# Menu and button lab

The current device-tested modification is the PTP exposure remap. This note records additional **offline** menu research from the exact official B700 V1.6 main payload. No new candidate on this page has been installed.

## Auto-off: a 60-minute choice

Nikon documents four Auto-off choices: 30 seconds, 1 minute, 5 minutes and 30 minutes. See the [B700 reference manual, Auto Off](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=184), printed page170. The native setter and inverse getter match those four durations in seconds. A small candidate changes the fourth choice to 3600 seconds and points that selectable English row to an existing `60 min` string.

| Component | Execution address | Evidence |
| --- | --- | --- |
| Auto-off selection setter | `0x000eb2d0` | Slice after the native cursor getter writes the selected duration to both active and configured RAM words. |
| Auto-off selection getter | `0x000e79f8` | Native ARM maps each of the four durations back to its menu index. |
| Active/configured duration | `0xc1c166b0` / `0xc1c166b4` | Both receive the same selected seconds in the tested setter slice. |
| Menu selection cursor getter | `0x00244324` | Reads the cursor byte at state offset `0x99`. |
| Timer parameter builder | `0x001730a0` | Calls the rounding helper and native division, then stores the quotient in a byte. Its full platform-dependent path has not been executed. |
| Timer rounding helper | `0x00174504` | Supplies the operands 30 and `seconds + 29` to native integer division. |
| Integer division | `0x003aa7d0` | Native ARM execution returns `(seconds + 29) // 30` for the tested durations. |
| Auto-off descriptor | `0x0075a9f4` | Its child-row pointer at `+20` is `0x00757388`, with four rows. |
| Last selectable text pointer | `0x007573c4` | Changes only this row's English pointer from `30 min` to the already present `60 min` text. |

The [source-only journal](../patches/menu_auto_off_60m_v16.json) produces SHA-256 `82f457c1a3721a38c89dc6c838c20cc9e080b395b27289e5e8f804a950b7cc6d`. It changes six actual main-payload bytes in three spans. The [build audit](../evidence/menu_mods_autooff_audit.json) verifies the six section sums and unchanged other five records. The [native probe](../analysis/menu_mods_lab.py) runs all four selection indices, both RAM writes, inverse mapping and native timer-unit conversion; the [results](../evidence/menu_mods_autooff_lab.json) show the first three choices unchanged and the final timer-unit byte changing from 60 to 120.

This is a prepared timer candidate, not a measured 60-minute standby period. Before a physical test, the existing Auto-off setting should be changed to **1 minute**, because the camera stores seconds rather than merely the choice index. A retained old value of 1800 seconds would reach the modified getter's fallback index zero; the probe explicitly records that case. After a test update, select the new 60-minute row again. On-screen summary graphics, non-English labels, persistence across a power cycle and actual standby timing remain unverified. This does not change Nikon's separate fixed timers during menus, playback or cable use.

## SDK metadata and the native Fn interface

The examined native descriptor consists of a 20-byte row followed by 20 bytes of child/options metadata. Its first words are a label pointer, rendering callback, two geometry words and a row identifier. At `+20` is the child-row pointer; the low byte of the following packed word is the child count in the examined examples. Selectable child rows use the same 20-byte row shape. This is a useful foundation for a real submenu: a new menu needs coherent rows, cursor lookup, action dispatch and state/persistence handling, rather than a changed title alone.

The payload also contains generic labels for a FUNC button, action-button assignments and AF bracketing. Several have no direct aligned pointer references. Their presence does not establish a working B700 menu or button route. The tenth Fn assignment described below uses the actual Nikon interface; an aggregate MODS submenu remains a separate future feature.

The [actual B700 Fn controls](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=85), printed page71, already support nine assigned functions: image quality, image size, Picture Control, white balance, metering, continuous mode, ISO sensitivity, AF area mode and vibration reduction. The B700 also already includes peaking (manual printed page176). These existing features should not be presented as new mods. Exact ASCII/UTF-16LE searches for `Fn button`, `Peaking`, `Zoom memory` and `Exposure bracketing` initially found no literal match in the six decoded records. Expanding the ordinary LZSS initialized-data section then found all four. This distinguishes the actual Nikon resource layer from the older SDK fallback strings described above.

## Actual Nikon runtime resources

The main payload's native section descriptors identify two additional RAM images. `.ROM.data` occupies main-payload offset `0xc2b800` for `0x187fcd` bytes and expands to `0x3e5c44` bytes at `0xc0ceb800`. `.ROM.prog` occupies offset `0xdb3800` for `0xa064` bytes and expands to `0xf700` bytes at `0xc10d1800`. Their ordinary LZSS streams use a zero-initialized 4096-byte dictionary with initial cursor `0xfee`. Both expanded sizes and exact SHA-256 hashes are checked by the independent [runtime extractor](../analysis/runtime_sections.py); [section metadata](../evidence/menu_mods_runtime_sections.json). The P610 project documents the same ordinary compression family. This extraction does not alter any container or runtime section.

The actual English resource pointer table is at `0xc0d78c00` in expanded `.data` and contains 1976 entries. The language-table array at `0xc0d6d838` contains 37 compiled table pointers; this is not a claim that all 37 are selectable in a region-specific camera menu. English is table index1. The native ARM function at `0x00678674` reads the current language through `0x006786b4`, then loads `language_table[language][resource_id]`. Its language byte is at `0xc1d4be48`.

The [runtime UI probe](../analysis/menu_runtime_ui_lab.py) maps the actual initialized data, selects synthetic English state and executes that complete native getter without replacing its helpers. It resolves resource `0x0320` to `Fn button`, `0x0042` to `Exposure bracketing`, `0x020f` to `Auto off`, `0x0215` to `Peaking`, `0x0217` to `Firmware version` and `0x0256` to `30 min`; [results](../evidence/menu_mods_runtime_ui.json). These are native lookup results, not a physical LCD test.

Two small source journals target this actual resource layer: [an English firmware marker](../patches/runtime_firmware_label_poc_v16.json) and [the English 60-minute Auto-off label](../patches/runtime_autooff_60m_label_v16.json). They use offsets in expanded `runtime.data`, rather than offsets in the raw main payload. The latter must be coordinated with the timer setter/getter change; a label alone changes no timer. A source journal also requires a compression-aware build and post-repack verification before it identifies a reproducible update file. The stock Auto-off summary callback uses separate three-byte bitmap-resource codes, so that summary remains a distinct display path.

## Actual Fn rows and bitmap rendering

The nine assignment rows are in initialized RAM at `0xc1001b34`. Each is 12 bytes: a packed row/index word, a bitmap-resource ID and a text-resource ID. The separate count word at main execution address `0x00a75ae8` is9, and pointer-table slot0 at `0x00a75b4c` points to these rows. This native arrangement matches the nine functions documented by Nikon.

| Index | Bitmap-resource ID | Text-resource ID | English resource |
| --- | --- | --- | --- |
| 0 | `0x068f` | `0x002e` | Image quality |
| 1 | `0x0690` | `0x0031` | Image size |
| 2 | `0x01ae` | `0x004e` | Picture Control |
| 3 | `0x01af` | `0x0085` | White balance |
| 4 | `0x0424` | `0x0098` | Metering |
| 5 | `0x025f` | `0x009c` | Continuous |
| 6 | `0x01ad` | `0x00aa` | ISO sensitivity |
| 7 | `0x01ab` | `0x00c7` | AF area mode |
| 8 | `0x02dd` | `0x0241` | Vibration reduction |

Other slots of the pointer/count arrays describe the actual quality, image-size, Picture Control and other popups. A final `Fn button` row uses bitmap `0x01ac` and text ID `0x0320`. The [independent bitmap proof](../analysis/fn_aeb_action_key_lab.py) follows native renderer `0x0027cef8`: kind1 reads the row's bitmap ID, function `0x00678610` resolves its graphic handle, and the renderer calls the graphic object's drawing method. The resource `0x01ac` is the existing generic Fn icon. These values do not select actions.

Native list code at `0x0027bf04` loads the count and row pointer arrays and handles pages of seven items. Actual action selection follows the stored assignment index, a startup index-to-frame map, the popup frame and its SDK setting descriptor. Changing an icon or label alone does not implement that route.

The public P610 [native-menu experiment](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools/tree/main/native-dng-1.0/v10) provides a related example of coordinated row, cursor, callback and state changes. Its addresses and state encoding do not transfer directly to the B700.

## A tenth Fn assignment: exposure bracketing

The [GUI-v2 Fn AEB journal](../patches/fn_aeb_shortcut_gui_v2_lab_v16.json) adds a tenth assignment in an offline candidate. The original nine rows are copied from the supplied stock image; the new row uses the existing Fn bitmap and actual `Exposure bracketing` title resource `0x00c2`. Fn1 and Fn2 retain separate native setting bytes. Selecting index 9 opens frame 22, which originally had zero rows and no setting callback. Existing white-balance subdialogs in frames 10-18 stay intact.

Frame 22 supplies Off, three AEB spacings and the existing Fn return row. Off uses native bitmap `0x025a`, independently decoded as the generic `OFF` graphic. Spacing text uses native kind2 UTF-16 records and current-language resources `0x00c4`-`0x00c6`. Each spacing string has four characters in all 37 compiled language tables, fitting the existing 20-byte content record. Composed AEB-spacing modifications therefore reach this picker through the same actual resources and native setter. Hidden retained states above index 3 initialize the picker at 0 without changing the underlying AEB state; the picker never exposes hidden five-shot modes.

GUI v2 checks the complete native program getter, allowing P/S/A, and calls the ordinary AEB GUI predicate at `0x00160898`. That exact routine already governs ordinary shooting-menu slot 8 and the AEB state-packing path. It preserves checks for self-timer, smile timer, Multiple exposure mode, Monochrome including custom Picture Controls, and another native scene field. The relevant interaction restrictions appear in [Nikon's reference manual, printed page 82](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf#page=96). The original 22 Fn availability records are copied unchanged; four new predicates govern the AEB choices while the return row remains selectable.

An earlier [restricted prototype](../patches/fn_aeb_shortcut_lab_v16.json) incorrectly borrowed an operating-status check from PTP property `0x500e`. Native execution showed that the real program getter works independently of that USB/PTP gate. The historical prototype remains separately pinned for layout research and is excluded from installation profiles. GUI v2 removes that check and uses the existing ordinary GUI predicate. This was a context error caught before any physical test of the Fn extension.

| Route | Native address or state | Verified behavior |
| --- | --- | --- |
| Fn1 / Fn2 assignment | `0xc1cecc03` / `0xc1cecc04` | Native setter/getter round-trip indices 0-9 for both buttons; assignment persistence handoff excluded. |
| Stored assignment getter | `0x001d5430` | Returns property `0x012f + index`. |
| Button startup | `0x0027d8fc` | Original indices 0-8 preserve frames 1-9; index 9 selects frame 22. |
| Selection edge | `0x0027dc34` | Complete native edge block preserves existing transitions, including white-balance subdialogs. |
| Current-value getter | `0x001d545c` | Frame 22/property `0x0144` reads bounded ordinary AEB; other tested getters retain results and flags. |
| SDK record | `0x0074dc28` | The existing descriptor resolves the bounded AEB setting callback. |
| Program getter | `0x001cbe94(2)` | Native fixtures distinguish P/S/A from M without a PTP status dependency. |
| Ordinary AEB GUI predicate | `0x00160898` | The actual menu's timer, Multiple exposure, Monochrome and scene checks are reused. |
| Multiple exposure binding | `0x0074d9d0` / `0x000ecf40` | Native resource `0x00ea` identifies Multiple exposure mode; activation disables AEB. |
| Popup availability builder | `0x0027ce40` | New predicates gray only four AEB choices; stock records remain unchanged. |
| Cursor navigation | `0x0027dd60` | Wraps over five choices and skips unavailable AEB choices to Fn return. |
| Complete ordinary AEB SDK setter | `0x000ee274` | The guarded Fn route reaches the same complete setter and native getter result as ordinary GUI use. |

The [GUI constraint probe](../analysis/menu_fn_gui_aeb_constraints_lab.py) executes the complete original predicate, ordinary menu navigation and timer getter. The [GUI-v2 probe](../analysis/menu_fn_aeb_gui_v2_lab.py) then verifies 108 availability fixtures across operating statuses 0/1/2 and 504 guarded application calls through their complete native returns. Its allowed cases match 108 complete ordinary SDK setter snapshots. Every checked call preserves SP and r4-r11 on an explicitly selected ARM926 CPU, with no instruction or external-call stubs. The [ordinary SDK interaction probe](../analysis/aeb_gui_constraints_lab.py) separately identifies Multiple exposure mode and checks complete AEB/Multiple-exposure/Continuous setter returns. Stored Continuous selection remains present in those native fixtures; physical capture arbitration remains untested.

The [post-repack probe](../analysis/menu_fn_gui_v2_post_repack_lab.py) runs the already built and decoded candidate without reapplying changes. It verifies the 11 actual main components, helper bytes, appended tables and loader lengths. Regression checks cover both Fn assignments/startup paths, 24 current-value getters, six hidden-state fixtures, 141 old popup states, 250 complete selection edges, all 37 current-language spacing resources and 20 navigation cases. Old paths use the same composed resource prefix, so intentional Toolbox label changes remain part of the tested image. [Standalone post-repack results](../evidence/menu_mods_fn_gui_v2_post_repack_lab.json), [Fn plus marker results](../evidence/menu_mods_nikon_fn_aeb_v2_post_repack_lab.json), [Toolbox v3 results](../evidence/menu_mods_nikon_toolbox_v3_post_repack_lab.json). The Toolbox run verifies its intentional third spacing of +/-2.0 EV against the same composed ordinary setter, rather than imposing stock +/-1.0 expectations.

The extension adds 312 bytes of original ARMv5 code after `.text` and 612 bytes after initialized `.data`. The new tables end at `0xc10d16a8`, leaving 344 bytes before `.prog`. The typed builder owns both text lengths, the data length, rounding of 512-byte source read units and fixed-slot repacking. The physical NAND page geometry has not been established. The standalone GUI-v2 source journal produces firmware SHA-256 `3798fec92633e600e3a2fc97408c65c22452bda4006641a8115c4267614f329f` under the pinned builder. Its successful native emulation does not establish a camera boot, LCD appearance, physical button response, power-cycle persistence or safe installation.

Before returning to official firmware, assign **both Fn buttons to stock functions**. The official assignment list contains nine rows, while a retained custom index 9 could leave an untested stock-menu cursor state after restoration.

## Reproduce the offline timer check

Use a privately extracted official V1.6 `main.payload` and install `unicorn`:

```powershell
python analysis/menu_mods_lab.py --main build/main.payload
python analysis/menu_fn_routing_lab.py --main build/main.payload
python analysis/menu_fn_aeb_lab.py --main build/main.payload
python analysis/menu_fn_aeb_gui_v2_lab.py --main build/main.payload --json build/fn_gui_v2_probe.json
```

The probe checks the main payload's exact SHA-256, runs synthetic RAM cases, and prints sanitized results. It performs no USB, SD-card, firmware update or nonvolatile write.
