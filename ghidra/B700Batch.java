// Decompile selected B700 ARM entry points from a private local main.payload.
// Usage with analyzeHeadless: -postScript B700Batch.java output.txt 0x0010ae40 ...
// @category Nikon B700

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;

import java.io.BufferedWriter;
import java.nio.file.Files;
import java.nio.file.Path;

public class B700Batch extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 2) throw new IllegalArgumentException("Need output path and at least one address");
        Path output = Path.of(args[0]);
        DecompInterface decompiler = new DecompInterface();
        decompiler.toggleCCode(true);
        decompiler.toggleSyntaxTree(false);
        decompiler.setSimplificationStyle("decompile");
        if (!decompiler.openProgram(currentProgram)) throw new IllegalStateException("Decompiler unavailable");
        try (BufferedWriter writer = Files.newBufferedWriter(output)) {
            for (int index = 1; index < args.length; index++) {
                monitor.checkCancelled();
                Address address = toAddr(args[index]);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) {
                    disassemble(address);
                    function = createFunction(address, "B700_" + args[index].replace("0x", ""));
                }
                writer.write("\n===== " + address + " =====\n");
                if (function == null) {
                    writer.write("Function not recognized\n");
                    continue;
                }
                DecompileResults result = decompiler.decompileFunction(function, 90, monitor);
                writer.write("status " + result.getErrorMessage() + "\n");
                if (result.decompileCompleted() && result.getDecompiledFunction() != null)
                    writer.write(result.getDecompiledFunction().getC());
                writer.flush();
            }
        } finally {
            decompiler.dispose();
        }
    }
}
