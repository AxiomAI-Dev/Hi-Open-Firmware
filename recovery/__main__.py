"""Interfaz de Hi Open Recovery para archivos locales."""
import argparse
import json
from pathlib import Path

from recovery.artifacts import (
    ARTIFACTS, image_info, local_path, manifest_for, read_manifest, restoration_plan, verify_backup,
)
from recovery.lab import run_lab


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("lab", help="Ejecuta escenarios en memoria")
    for name in ("inventory", "verify", "plan"):
        command = commands.add_parser(name)
        command.add_argument("backup", type=Path)
        command.add_argument("manifest", type=Path)
    image = commands.add_parser("image")
    plan = commands.choices["plan"]
    for command in (image, plan):
        command.add_argument("image", type=Path)
        command.add_argument("--expect", choices=ARTIFACTS)
    plan.add_argument("--profile", required=True)
    plan.add_argument("--family", required=True)
    plan.add_argument("--revision")
    args = parser.parse_args(argv)
    try:
        if args.command == "lab":
            result = run_lab()
        elif args.command == "image":
            result = image_info(args.image, args.expect)
        else:
            manifest_path = local_path(args.manifest)
            root = local_path(args.backup)
            if manifest_path.is_relative_to(root):
                raise ValueError("El manifiesto debe estar fuera de la copia")
            if args.command == "inventory":
                result = manifest_for(root)
                with manifest_path.open("x", encoding="utf-8") as stream:
                    json.dump(result, stream, indent=2, sort_keys=True)
                    stream.write("\n")
                result = {"files": len(result["files"])}
            else:
                result = verify_backup(root, read_manifest(manifest_path))
                if args.command == "plan":
                    result = restoration_plan(image_info(args.image, args.expect), result,
                                              args.profile, args.family, args.revision)
        print(json.dumps(result, indent=2, ensure_ascii=True))
        if args.command == "verify":
            return int(not result["inventory_complete"])
        if args.command == "image":
            return int(result["status"] != "verified")
        if args.command == "plan":
            return 3
        return 0
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
