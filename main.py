from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from watcher.browser import PageFetcher
from watcher.config import load_config
from watcher.runner import Watcher


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Watch mobile.de, autoscout24.ch and kleinanzeigen.de for car deals.")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.json"))
    parser.add_argument("--dry-run", action="store_true", help="Print matches only: no database writes, no alerts.")
    parser.add_argument("--profile", action="append", dest="profiles", help="Only run this profile id (repeatable).")
    parser.add_argument("--source", action="append", dest="sources", help="Only run this source (repeatable).")
    parser.add_argument("--headed", action="store_true", help="Show the browser window.")
    parser.add_argument("--headless", action="store_true", help="Hide the browser window.")
    parser.add_argument("--warmup", action="store_true",
                        help="Open the persistent Chrome profile on each site so you can accept cookies / pass checks.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug logging.")
    return parser.parse_args()


def warm_up(config) -> int:
    if not config.browser.user_data_dir:
        logging.error("Set browser.user_data_dir in config.json before warming up a profile.")
        return 1
    config.browser.headless = False
    with PageFetcher(config.browser) as fetcher:
        fetcher.warm_up(config.warmup_urls)
    logging.info("Profile saved to %s", config.browser.user_data_dir)
    return 0


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    config = load_config(args.config.resolve())
    if args.headed:
        config.browser.headless = False
    if args.headless:
        config.browser.headless = True
    if args.warmup:
        return warm_up(config)
    Watcher(config, dry_run=args.dry_run, profile_ids=args.profiles, source_names=args.sources).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
