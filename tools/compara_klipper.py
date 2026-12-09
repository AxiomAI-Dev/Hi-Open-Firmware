"""Genera evidencia de la divergencia de repositorios Git ya descargados."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HI = ROOT / "upstream/hi-klipper"
KLIPPER = ROOT / "upstream/klipper"
BASE = "9b60daf62dd7c02164c53f2baa72e3e6c8af441f"
IMPORT = "1f002fe57154176cde828d6fc5d5813c0049eabd"
HI_REF = "646b6aaaa4dc1fe9c4f773f1a425ea4666e5ed9b"
MODERN = "e6c3e65fd583f2759f60dbec20a559e45d08fbd3"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], encoding="utf-8").strip()


def comparison():
    if git(HI, "rev-parse", f"{IMPORT}^") != BASE:
        raise ValueError("La base ya no coincide con el padrón de investigación")
    subprocess.run(
        ["git", "-C", str(KLIPPER), "merge-base", "--is-ancestor", BASE, MODERN],
        check=True,
    )
    return {
        "Base histórica": git(KLIPPER, "show", "-s", "--format=%H %cI %s", BASE),
        "Publicación Hi": git(HI, "show", "-s", "--format=%H %cI %s", IMPORT),
        "Klipper moderno fijado": git(KLIPPER, "show", "-s", "--format=%H %cI %s", MODERN),
        "Commits upstream desde la base": git(KLIPPER, "rev-list", "--count", f"{BASE}..{MODERN}"),
        "Resumen base histórica a publicación Hi": git(HI, "diff", "--no-ext-diff", "--shortstat", BASE, IMPORT),
        "Cambios de la publicación a main": git(HI, "diff", "--no-ext-diff", "--name-status", IMPORT, HI_REF),
        "Archivos cambiados entre la base y el tag": git(HI, "diff", "--no-ext-diff", "--name-status", "-M", BASE, IMPORT),
        "Balance por archivo": git(HI, "diff", "--no-ext-diff", "--numstat", "-M", BASE, IMPORT),
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = "".join(f"## {label}\n{value}\n\n" for label, value in comparison().items())
    args.output.write_text(report.rstrip() + "\n", encoding="utf-8", newline="\n")
