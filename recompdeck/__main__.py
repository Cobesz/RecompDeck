"""Small command-line entry point for debugging the backend outside Decky."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .service import RecompService


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="recompdeck", description="RecompDeck backend CLI")
    parser.add_argument("command", choices=["snapshot", "refresh", "rescan"], nargs="?", default="snapshot")
    parser.add_argument("--data-dir", default="", help="Override the RecompLauncher data folder")
    parser.add_argument("--settings-dir", default="", help="Plugin settings folder")
    parser.add_argument("--runtime-dir", default="", help="Plugin runtime folder")
    parser.add_argument("--force", action="store_true", help="Refresh network caches")
    parser.add_argument("--json", action="store_true", help="Print JSON (default)")
    args = parser.parse_args(argv)
    env = dict(os.environ)
    settings_dir = args.settings_dir or env.get("DECKY_PLUGIN_SETTINGS_DIR") or str(
        Path(env.get("HOME") or os.path.expanduser("~")) / ".config" / "recompdeck-cli"
    )
    if args.data_dir:
        env["RECOMPDECK_DATA_DIR"] = args.data_dir
    service = RecompService(settings_dir=settings_dir, runtime_dir=args.runtime_dir or None, env=env)
    try:
        if args.command == "refresh":
            data = service.refresh(force=args.force)
        elif args.command == "rescan":
            data = service.rescan_roms()
        else:
            data = service.get_snapshot()
    finally:
        service.close()
    json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
