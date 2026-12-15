from __future__ import annotations

import argparse
import json

from .reader import UKFReader
from .packaging import validate_package
from .migration import migrate_020_to_030


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect a UKF package independently of the UKF website.")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "inspect"):
        sub = commands.add_parser(command)
        sub.add_argument("package")
    search = commands.add_parser("search")
    search.add_argument("package")
    search.add_argument("query")
    search.add_argument("--phrase", action="store_true")
    migrate = commands.add_parser("migrate", help="Migrate a valid UKF 0.2.0-draft package to 0.3.0.")
    migrate.add_argument("package")
    migrate.add_argument("output")
    args = parser.parse_args()
    if args.command == "migrate":
        print(json.dumps(migrate_020_to_030(args.package, args.output), indent=2))
        return 0
    if args.command == "validate":
        report = validate_package(__import__("pathlib").Path(args.package))
        print(json.dumps(report.model_dump(mode="json"), indent=2))
        return 0 if report.valid else 1
    reader = UKFReader(args.package)
    if args.command == "inspect":
        print(json.dumps({"manifest": reader.manifest.model_dump(mode="json"),
                          "documents": [item.model_dump(mode="json") for item in reader.documents],
                          "pages": len(reader.pages), "chunks": len(reader.chunks)}, indent=2, ensure_ascii=False))
        return 0
    print(json.dumps([hit.model_dump(mode="json") for hit in reader.search(args.query, phrase=args.phrase)],
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
