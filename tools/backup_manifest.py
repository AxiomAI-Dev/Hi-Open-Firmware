"""Crea o verifica un manifiesto SHA-256 de una copia local ya exportada."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import stat


def inventory(root):
    if not root.is_dir() or is_indirect(root.lstat()):
        raise ValueError("Se requiere un directorio local ordinario")
    files = {}
    for folder, subdirs, entries in root.walk(on_error=_raise):
        for name in subdirs + entries:
            path = folder / name
            info = path.lstat()
            if is_indirect(info):
                raise ValueError(f"Objeto indirecto en la copia: {path}")
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"Archivo no regular: {path}")
            with path.open("rb") as handle:
                digest = file_digest(handle, "sha256").hexdigest()
            after = path.stat()
            if (info.st_size, info.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ValueError(f"El archivo cambió durante la lectura: {path}")
            files[path.relative_to(root).as_posix()] = {"size": info.st_size, "sha256": digest}
    return files


def is_indirect(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _raise(error):
    raise error


def differences(expected, actual):
    return {
        "missing": sorted(expected.keys() - actual.keys()),
        "unexpected": sorted(actual.keys() - expected.keys()),
        "changed": sorted(path for path in expected.keys() & actual.keys() if expected[path] != actual[path]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "verify"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        if args.manifest.resolve().is_relative_to(args.directory.resolve()):
            raise ValueError("El manifiesto debe estar fuera del directorio inventariado")
        files = inventory(args.directory)
        if args.action == "create":
            if not files:
                raise ValueError("La copia está vacía")
            with args.manifest.open("x", encoding="utf-8") as handle:
                json.dump({"schema": 1, "files": files}, handle, indent=2, sort_keys=True)
                handle.write("\n")
        else:
            stored = json.loads(args.manifest.read_text(encoding="utf-8"))
            if not isinstance(stored, dict) or stored.get("schema") != 1 or not isinstance(stored.get("files"), dict):
                raise ValueError("Manifiesto incompatible")
            delta = differences(stored["files"], files)
            if any(delta.values()):
                print(json.dumps(delta, ensure_ascii=False))
                return 1
        print(f"{len(files)} archivos registrados correctamente")
        return 0
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
