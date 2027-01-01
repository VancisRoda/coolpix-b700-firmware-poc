// Export analysis metadata, without firmware instructions or decompiled code.
// @category Nikon B700

import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import java.io.BufferedWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Set;
import java.util.TreeSet;

public class B700Inventory extends GhidraScript {
    private String quote(String value) {
        return "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
    }

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 1) throw new IllegalArgumentException("Expected output JSON path");
        int count = 0;
        try (BufferedWriter writer = Files.newBufferedWriter(Path.of(args[0]))) {
            writer.write("{\"scope\":\"Ghidra function and direct-call metadata; names and boundaries are analysis hypotheses, not a complete semantic interpretation\",\"functions\":[\n");
            FunctionIterator functions = currentProgram.getFunctionManager().getFunctions(true);
            while (functions.hasNext()) {
                monitor.checkCancelled();
                Function function = functions.next();
                if (count++ > 0) writer.write(",\n");
                writer.write("{\"address\":" + quote(function.getEntryPoint().toString())
                    + ",\"name\":" + quote(function.getName())
                    + ",\"body_bytes\":" + function.getBody().getNumAddresses()
                    + ",\"end\":" + quote(function.getBody().getMaxAddress().toString())
                    + ",\"callees\":[");
                Set<String> callees = new TreeSet<>();
                for (Function called : function.getCalledFunctions(monitor))
                    callees.add(called.getEntryPoint().toString());
                int n = 0;
                for (String called : callees) {
                    if (n++ > 0) writer.write(",");
                    writer.write(quote(called));
                }
                writer.write("]}");
            }
            writer.write("\n],\"function_count\":" + count + "}\n");
        }
        println("Exported " + count + " function records");
    }
}
