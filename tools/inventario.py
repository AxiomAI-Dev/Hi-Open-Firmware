"""Captura referencias Git y metadatos públicos de los checkouts del proyecto."""
import argparse
import json
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
REPOS = [
  [
    "hi-klipper",
    "CrealityOfficial/Hi_Klipper"
  ],
  [
    "klipper",
    "Klipper3d/klipper"
  ],
  [
    "moonraker",
    "Arksine/moonraker"
  ],
  [
    "creality-cfs-klipper",
    "gitstonelabs/creality-cfs-klipper"
  ],
  [
    "modded-creality-hi-cfs-combo",
    "gitstonelabs/modded-creality-hi-cfs-combo"
  ],
  [
    "creality-hi-klipper-tweaks",
    "nachorepara/creality-hi-klipper-tweaks"
  ],
  [
    "creality-hi-tool",
    "jperry004/creality-hi-tool"
  ],
  [
    "kamp-k2",
    "grant0013/KAMP-K2"
  ],
  [
    "cfs-reverse-engineering",
    "fake-name/cfs-reverse-engineering"
  ],
  [
    "klipper-cfs",
    "ityshchenko/klipper-cfs"
  ],
  [
    "kamp",
    "kyleisah/Klipper-Adaptive-Meshing-Purging"
  ],
  [
    "creality-klipper-unlocked",
    "gitstonelabs/creality-klipper-unlocked"
  ]
]

def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], encoding="utf-8"
    ).strip()


def inventory():
    rows = []
    for name, slug in REPOS:
        repo = ROOT / "upstream" / name
        url = f"https://github.com/{slug}.git"
        if git(repo, "remote", "get-url", "origin") != url:
            raise ValueError(f"Origen inesperado: {repo}")
        request = Request(
            f"https://api.github.com/repos/{slug}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "Hi-Open-Firmware"},
        )
        with urlopen(request, timeout=30) as response:
            meta = json.load(response)
        branch = meta["default_branch"]
        commit = git(repo, "rev-parse", "HEAD")
        remote_commit = git(repo, "ls-remote", "origin", f"refs/heads/{branch}").split()[0]
        if git(repo, "status", "--porcelain"):
            raise ValueError(f"Copia de trabajo modificada: {repo}")
        rows.append({
            "name": name,
            "repo": slug,
            "url": url,
            "branch": branch,
            "commit": commit,
            "remote_commit": remote_commit,
            "commit_date": git(repo, "show", "-s", "--format=%cI", commit),
            "describe": git(repo, "describe", "--tags", "--always", commit),
            "tags": git(repo, "tag", "--sort=-version:refname").splitlines()[:5],
            "archived": meta["archived"],
            "disabled": meta["disabled"],
            "issues_enabled": meta["has_issues"],
            "github_license": (meta["license"] or {}).get("spdx_id"),
            "license_files": [
                item for item in git(repo, "ls-tree", "--name-only", commit).splitlines()
                if item.startswith(("LICENSE", "COPYING"))
            ],
            "pushed_at": meta["pushed_at"],
        })
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(inventory(), indent=2) + "\n", encoding="utf-8")
