"""Inventaría artefactos publicados a partir de objetos Git locales, sin cargarlos."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess

from elftools.elf.elffile import ELFFile

SUFFIXES = {".so", ".a", ".o", ".bin"}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def inspect_elf(data):
    elf = ELFFile(BytesIO(data))
    dynamic = elf.get_section_by_name(".dynamic")
    symbols = elf.get_section_by_name(".dynsym")
    object_symbols = elf.get_section_by_name(".symtab") if elf.header.e_type == "ET_REL" else None
    attributes = elf.get_section_by_name(".ARM.attributes")
    arm = {}
    if attributes is not None:
        for vendor in attributes.iter_subsections():
            for section in vendor.iter_subsubsections():
                for attr in section.iter_attributes():
                    if attr.tag in ("TAG_CPU_NAME", "TAG_CPU_ARCH", "TAG_VFP_ARGS", "TAG_FP_ARCH"):
                        arm[attr.tag] = attr.value
    return {
        "class": elf.elfclass,
        "machine": elf.header.e_machine,
        "type": elf.header.e_type,
        "endian": "little" if elf.little_endian else "big",
        "flags": f"0x{elf.header.e_flags:08x}",
        "arm_attributes": arm,
        "needed": sorted(tag.needed for tag in dynamic.iter_tags("DT_NEEDED")) if dynamic is not None else [],
        "object_functions": sorted({
            symbol.name for symbol in object_symbols.iter_symbols()
            if symbol.name and symbol.entry.st_shndx != "SHN_UNDEF"
            and symbol.entry.st_info.type == "STT_FUNC"
            and symbol.entry.st_info.bind in ("STB_GLOBAL", "STB_WEAK")
        }) if object_symbols is not None else [],
        "exports": sorted({
            symbol.name for symbol in symbols.iter_symbols()
            if symbol.name and symbol.entry.st_shndx != "SHN_UNDEF"
            and symbol.entry.st_info.bind in ("STB_GLOBAL", "STB_WEAK")
        }) if symbols is not None else [],
    }


def inspect_archive(data):
    # The published FFTW archives use conventional ar member headers.
    offset = 8
    machines = Counter()
    while offset < len(data):
        header = data[offset:offset + 60]
        if len(header) != 60 or header[-2:] != b"`\n":
            raise ValueError("Invalid ar member header")
        size = int(header[48:58].strip())
        end = offset + 60 + size
        if size < 0 or end > len(data):
            raise ValueError("Invalid ar member size")
        member = data[offset + 60:end]
        if member.startswith(b"\x7fELF"):
            elf = ELFFile(BytesIO(member))
            label = f"{elf.header.e_machine}/ELF{elf.elfclass}"
            machines[label] += 1
        offset = end + size % 2
    return dict(sorted(machines.items()))


def inventory(repo, revision):
    commit = git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    paths = git(repo, "ls-tree", "-rz", "--name-only", commit).decode().split("\0")
    results = []
    for name in paths:
        if Path(name).suffix not in SUFFIXES:
            continue
        data = git(repo, "show", f"{commit}:{name}")
        record = {
            "path": name,
            "size": len(data),
            "sha256": sha256(data).hexdigest(),
        }
        if data.startswith(b"\x7fELF"):
            record.update(format="ELF", **inspect_elf(data))
        elif data.startswith(b"!<arch>\n"):
            record.update(format="ar", member_architectures=inspect_archive(data))
        else:
            record.update(format="opaque", first_bytes=data[:16].hex())
            record["ascii_version_markers"] = [
                marker.decode() for marker in sorted(set(re.findall(
                    rb"(?:mcu|noz|cfs|mot|bed)[0-9]_[0-9]{3}_[0-9A-Za-z]+", data
                )))[:20]
            ]
        results.append(record)
    return {"commit": commit, "artifacts": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = inventory(args.checkout, args.revision)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
