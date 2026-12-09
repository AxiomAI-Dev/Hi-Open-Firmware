// Exporta métricas de análisis estático y entradas CPython, sin copiar el desensamblado.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.symbol.Symbol;

public class WrapperEvidence extends GhidraScript {
    @Override
    public void run() throws Exception {
        FunctionManager functions = currentProgram.getFunctionManager();
        FunctionIterator iterator = functions.getFunctions(true);
        int analyzed = 0;
        while (iterator.hasNext()) {
            Function function = iterator.next();
            if (!function.isThunk()) {
                analyzed++;
            }
        }
        for (Symbol symbol : currentProgram.getSymbolTable().getAllSymbols(true)) {
            if (!symbol.getName().startsWith("PyInit_") || symbol.isExternal()) {
                continue;
            }
            Function entry = functions.getFunctionAt(symbol.getAddress());
            long entryAddresses = entry == null ? 0 : entry.getBody().getNumAddresses();
            println("WRAPPER_EVIDENCE\t" + currentProgram.getName() + "\t"
                    + currentProgram.getLanguageID() + "\t" + symbol.getName() + "\t"
                    + symbol.getAddress() + "\t" + entryAddresses + "\t" + analyzed);
        }
    }
}
