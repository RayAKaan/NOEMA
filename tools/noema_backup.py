#!/usr/bin/env python3
"""Phase 1.15 — backup, verify and restore a store from one command (workflow 12).

The library lives in `store/backup.py`; this is the entry point a person actually uses, and it
exists because "there is a backup function" and "a user can back up" are different claims.

    python3 tools/noema_backup.py backup   --store ~/.local/share/noema --to ./snapshot
    python3 tools/noema_backup.py verify   --from ./snapshot
    python3 tools/noema_backup.py restore  --from ./snapshot --store ./restored

A restore refuses a non-empty destination unless `--force` is given: overwriting a store by
accident is the one mistake in this file that cannot be undone.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from store.backup import BackupError, RestoreRefused, backup, restore, verify  # noqa: E402

EXIT_REFUSED = 4


def default_store() -> Path:
    return Path.home() / ".local" / "share" / "noema"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Back up, verify or restore a NOEMA store.")
    parser.add_argument("action", choices=["backup", "verify", "restore", "location"])
    parser.add_argument("--store", default=None, help="store directory (default: ~/.local/share/noema)")
    parser.add_argument("--to", default=None, help="destination for `backup`")
    parser.add_argument("--from", dest="source", default=None, help="a backup directory")
    parser.add_argument("--note", default="", help="recorded in the manifest")
    parser.add_argument("--force", action="store_true", help="allow restore over a non-empty store")
    args = parser.parse_args(argv)

    if args.action == "location":
        store = Path(args.store) if args.store else default_store()
        print(json.dumps({"store": str(store), "exists": store.exists()}, indent=2))
        return 0

    try:
        if args.action == "backup":
            if not args.to:
                parser.error("backup needs --to")
            manifest = backup(args.store or default_store(), args.to, note=args.note)
            print(json.dumps({"files": manifest["file_count"],
                              "bytes": manifest["total_bytes"],
                              "destination": args.to}, indent=2))
        elif args.action == "verify":
            if not args.source:
                parser.error("verify needs --from")
            manifest = verify(args.source)
            print(json.dumps({"ok": True, "files": manifest["file_count"]}, indent=2))
        else:
            if not args.source:
                parser.error("restore needs --from")
            manifest = restore(args.source, args.store or default_store(), force=args.force)
            print(json.dumps({"restored": manifest["file_count"],
                              "to": args.store or str(default_store())}, indent=2))
    except (BackupError, RestoreRefused) as error:
        print(f"noema_backup: {error.code}: {error.detail or error}", file=sys.stderr)
        return EXIT_REFUSED
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
