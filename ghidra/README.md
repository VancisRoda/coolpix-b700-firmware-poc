# Optional local Ghidra analysis

No Nikon-derived image or decompilation is hosted here. Use the exact official V1.6 `firmware.bin` on your own computer:

```powershell
python -m b700poc.inspect --firmware "C:\path\to\B700Update\firmware\firmware.bin" --extract-main "build\main.payload"
```

Import the private `main.payload` into Ghidra as **Raw Binary**, language **ARM:LE:32:v7**, image base **0x000c0000**, and run analysis. The [B700Batch.java](B700Batch.java) script accepts an output path and one or more execution addresses. For example, `0x0010ae40` is on the descriptor path for the first exposure table; `0x001be88c` is a section-sum check in the firmware loader. The results are decompiler approximations and should be checked against instructions and observed hardware behavior.

Do not commit `main.payload`, decompiler output containing substantial firmware-derived code, or captures from a camera. The `*.payload` pattern is in `.gitignore` as an extra safeguard.
