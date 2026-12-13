from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from watcher.browser import ChromeNotAvailable
from watcher.config import load_config
from watcher.daemon import Daemon
from watcher.runner import Watcher


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Watch mobile.de, autoscout24.ch and kleinanzeigen.de for car deals.")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.json"))
    parser.add_argument("--dry-run", action="store_true", help="Print matches only: no database writes, no alerts.")
    parser.add_argument("--profile", action="append", dest="profiles", help="Only run this profile id (repeatable).")
    parser.add_argument("--source", action="append", dest="sources", help="Only run this source (repeatable).")
    parser.add_argument("--daemon", action="store_true",
                        help="Connect to Chrome once and crawl every interval_minutes until stopped.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug logging.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    config = load_config(args.config.resolve())
    try:
        if args.daemon:
            Daemon(config, dry_run=args.dry_run, profile_ids=args.profiles, source_names=args.sources).run()
            return 0
        Watcher(config, dry_run=args.dry_run, profile_ids=args.profiles, source_names=args.sources).run()
    except ChromeNotAvailable as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
