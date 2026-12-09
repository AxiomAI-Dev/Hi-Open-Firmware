"""Inventaría las seis extensiones del tag mediante GNU binutils para ARM."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from struct import unpack_from
import subprocess

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "1f002fe57154176cde828d6fc5d5813c0049eabd"
MARKERS = re.compile(r"__[Pp]yx_(?:mdef|pw|pf|obj|scope_struct|t)_[A-Za-z0-9_]+")
SOURCE = re.compile(r"[A-Za-z0-9_/.-]+\.pyx\b")
NAME = re.compile(r"^klippy/extras/([a-z0-9_]+_wrapper)\.cpython-39\.so$")


def command(*args):
    return subprocess.check_output(args)


def symbols(nm, file, flag):
    output = command(nm, "-D", "--format=posix", flag, str(file)).decode()
    return sorted({line.split()[0] for line in output.splitlines() if line.strip()})


def method_candidates(data):
    """Localiza registros de tamaño y relocalización compatibles con PyMethodDef."""
    elf = ELFFile(BytesIO(data))
    text = elf.get_section_by_name(".text")
    base = text["sh_addr"]
    limit = base + text["sh_size"]
    rodata = elf.get_section_by_name(".rodata")
    names = rodata.data()
    name_base = rodata["sh_addr"]
    relatives = {
        rel["r_offset"] for rel in elf.get_section_by_name(".rel.dyn").iter_relocations()
        if rel["r_info_type"] == 23  # R_ARM_RELATIVE under the ARM ELF ABI.
    }
    found = []
    for section in elf.iter_sections():
        if not section.name.startswith(".data"):
            continue
        region = section.data()
        start = section["sh_addr"]
        for offset in range(0, len(region) - 15, 4):
            address = start + offset
            if address not in relatives or address + 4 not in relatives:
                continue
            name, function, flags, doc = unpack_from("<IIII", region, offset)
            if not (base <= (function & ~1) < limit and flags in (1, 3, 4, 8, 128, 130)):
                continue
            if doc and not name_base <= doc < name_base + len(names):
                continue
            index = name - name_base
            if not 0 <= index < len(names):
                continue
            terminator = names.find(b"\x00", index, index + 150)
            if terminator < 0 or not re.fullmatch(rb"[A-Za-z_]\w*", names[index:terminator], re.ASCII):
                continue
            found.append({
                "name": names[index:terminator].decode("ascii"),
                "record_va": f"0x{address:x}",
                "function_va": f"0x{function:x}",
                "c_flags": f"0x{flags:x}",
            })
    return found


def ghidra_results(path, modules):
    log = path.read_text(encoding="utf-8", errors="replace")
    rows = {}
    for match in re.finditer(r"WRAPPER_EVIDENCE\t([^\r\n]+)", log):
        name, language, entry, va, addresses, functions = match[1].split()[:6]
        if name in rows:
            raise ValueError(f"Resultado duplicado de Ghidra: {name}")
        rows[name] = {
            "language": language,
            "entry_symbol": entry,
            "entry_va": va,
            "function_body_addresses": int(addresses),
            "non_thunk_function_candidates": int(functions),
        }
    expected = {Path(module["path"]).name: module for module in modules}
    if rows.keys() != expected.keys():
        raise ValueError("El log de Ghidra no contiene las seis extensiones esperadas")
    for name, row in rows.items():
        if row["entry_symbol"] not in expected[name]["exports"]:
            raise ValueError(f"La entrada de Ghidra no coincide con nm para {name}")
    return {"modules": rows}


def inspect(tool_dir, evidence_dir):
    official = ROOT / "upstream/hi-klipper"

    def git(*args):
        return command("git", "-C", str(official), *args)

    def tool(name):
        path = tool_dir / ("arm-none-eabi-" + name)
        windows = path.with_suffix(".exe")
        return str((windows if windows.exists() else path).resolve())

    readelf, nm, strings, objdump = map(tool, ("readelf", "nm", "strings", "objdump"))
    evidence_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted(name for name in git("ls-tree", "-r", "--name-only", COMMIT).decode().splitlines() if NAME.fullmatch(name))
    if len(paths) != 6:
        raise ValueError("Se esperaban seis extensiones de la revisión fijada")
    modules = []
    for path in paths:
        name = NAME.fullmatch(path)[1]
        file = official / path
        data = file.read_bytes()
        if data != git("show", f"{COMMIT}:{path}"):
            raise ValueError(f"El archivo no coincide con Git: {path}")
        elf = command(readelf, "-hAWdS", str(file)).decode()
        if not re.search(r"Machine:\s+ARM\b", elf) or not re.search(r"Class:\s+ELF32\b", elf):
            raise ValueError(f"Arquitectura inesperada: {path}")
        text = command(strings, "-a", "-n", "5", str(file)).decode(errors="replace")
        entry = f"PyInit_{name}"
        symbol_rows = command(nm, "-DS", "--format=posix", "--defined-only", str(file)).decode()
        init = next(line.split() for line in symbol_rows.splitlines() if line.startswith(entry + " "))
        address, size = (int(value, 16) for value in init[2:4])
        disasm = command(
            objdump, "-d", f"--start-address={address}", f"--stop-address={address + size}", str(file)
        ).decode()
        for label, result in (("readelf", elf), ("strings", text), ("objdump", disasm)):
            (evidence_dir / f"{name}.{label}.txt").write_text(result, encoding="utf-8")
        selected = []
        for line in text.splitlines():
            if re.fullmatch(r"[A-Za-z_]\w{4,90}", line) and re.search(
                r"shutdown|error|filament|serial|motor|prtouch|heater|protect|cut_|sensor|timeout|register|flush|mcu|probe|align",
                line, re.IGNORECASE,
            ) and not line.startswith(("__pyx_", "PyExc_", "_ZN")):
                selected.append(line)
        modules.append({
            "path": path,
            "sha256": sha256(data).hexdigest(),
            "needed": sorted(re.findall(r"\(NEEDED\).*?\[(.*?)\]", elf)),
            "exports": symbols(nm, file, "--defined-only"),
            "imports": symbols(nm, file, "--undefined-only"),
            "cython_static_markers": sorted(set(MARKERS.findall(text))),
            "method_record_candidates": method_candidates(data),
            "init_symbol_va": f"0x{address:x}",
            "init_symbol_size": size,
            "source_path_markers": sorted(set(SOURCE.findall(text))),
            "semantic_string_markers": sorted(set(selected)),
            "init_disassembled_instructions": len(re.findall(r"^\s*[a-f0-9]+:\s+[a-f0-9]{4,8}\b", disasm, re.M)),
        })
    return {
        "commit": COMMIT,
        "binutils": command(objdump, "--version").decode().splitlines()[0],
        "modules": modules,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binutils", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--ghidra-log", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = inspect(args.binutils, args.raw)
    if args.ghidra_log:
        result["ghidra"] = ghidra_results(args.ghidra_log, result["modules"])
    result = json.dumps(result, indent=2) + "\n"
    args.output.write_text(result, encoding="utf-8", newline="\n")
