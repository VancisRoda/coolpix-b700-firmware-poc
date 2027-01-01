# Function atlas: coverage and reviewed roles

A broad Ghidra run exported **28,798 function-boundary hypotheses** and their recognized direct calls from the exact official V1.6 main payload. The analysis hit its configured 180-second limit; Ghidra reported231 seconds of analyzer work before exporting the snapshot. This is a partial automatic index, not a semantic interpretation of every function. Repeated decompiler errors and unresolved indirect control flow remain material limits.

The [CSV index](../evidence/function_index_partial.csv) contains addresses, generated analysis names, body sizes, direct callees and the reviewed roles available at export time. It contains no instruction bytes, decompiled Nikon code, camera media, serial number or local project path. The [summary](../evidence/function_atlas_summary.json) distinguishes unreviewed boundaries from annotated entries and instruction slices that Ghidra did not identify as separate functions.

Reviewed roles cover PTP exposure dispatch, compact exposure codes and menu indices, label selectors, immediate image-state arithmetic, recorder geometry, display-associated configuration rows and runtime overrides. The initialized LCD/EVF contexts revised the earlier interpretation of those configuration rows; they do not establish sensor readout constraints. Further video and menu roles are recorded in [the video semantic map](../evidence/video_semantic_atlas_lab.json) and [the menu map](../evidence/menu_mods_function_map.json). A data-flow link is claimed only where a probe or a static trace supports it. The matching byte offsets in two separate parameter structures do not by themselves prove that the same captured image passes through both.

## Reproduce the metadata export

Import your own exact official `main.payload` as described in [the Ghidra guide](../ghidra/README.md). Run `ghidra/B700Inventory.java` against your local project to export function and call metadata. For example:

```text
analyzeHeadless <project-directory> <project-name> -process main.payload -readOnly -analysisTimeoutPerFile 180 -scriptPath <repository>/ghidra -postScript B700Inventory.java <local-output>/inventory.json
```

Read the actual log to determine whether analysis completed. A successful process exit alone is insufficient: the run used here returned metadata even though it explicitly reported an analysis timeout. The tool's default names, boundaries and call edges require review before use as patch anchors.

```powershell
python analysis/function_atlas.py --main "build\main.payload" --inventory "build\inventory.json" --index-csv "build\function-index.csv" --json "build\function-summary.json" --analysis-timeout-seconds 180
```

The script verifies the official main-payload SHA-256, rejects duplicate or out-of-image entries, and joins the metadata with the reviewed-role annotations. Its output keeps unknown roles explicitly unreviewed. Extra analysis time can expand a snapshot, but only instruction inspection, bounded emulation and device observations establish what a routine does.

## Feature research linked to the atlas

The [exposure lab](EXPOSURE_FEATURES_LAB.md) advances from a changed descriptor to complete original setter/getter calls in emulated RAM. The [menu lab](MENU_MODS_LAB.md) identifies timer mapping, Fn selection and assignment routes, and the actual ordinary-menu AEB availability predicate. The [video lab](VIDEO_RESEARCH_LAB.md) follows a nominal rate from its selector through recorder and encoder parameters. These are focused semantic maps inside a larger firmware image, and the remaining unreviewed entries are retained as research work.
