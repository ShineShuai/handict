#!/usr/bin/env python3
"""Add characters to the web app's data folder, skipping those already stored.

fetch.py 朗明                   these characters
fetch.py --random 20            20 random ones from 通用规范汉字
fetch.py --common               all 通用规范汉字
fetch.py page.html page.txt     pages saved or copied from the browser (- = stdin)
fetch.py --refresh 朗           download again; with -n N, N of the stored ones
"""
import argparse
import gzip
import inspect
import json
import os
import random
import sys
import time
from pathlib import Path
from txcx import get_hanzi_page, UA

import opendata
from export import OUT, SAVED, load, merge, problems, reindex, report, stored, write
from parse import CACHE, PAGES, parse, stamp

MIN_DELAY = 5.0
MAX_UNUSABLE = 3  # downloads in a row that lack core fields: the layout changed
PROCESS_SECONDS = 10  # about what reading the open data files takes for one character


def accepts(function, name):
    try:
        return name in inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False


def request_page(char, agent, progress=None):
    """The character's page as bytes, or None if the site has none (404).

    If txcx.get_hanzi_page has a keyword on_progress(received_bytes, total_bytes_or_None),
    it is passed one, and `progress(fraction, seconds, label)` is told how far the page is."""
    options = {}
    if progress and accepts(get_hanzi_page, "on_progress"):
        def report(received, total=None):
            if total:
                progress(min(1.0, received / total), 0.3, "下载中")
        options["on_progress"] = report
    try:
        return get_hanzi_page(char, agent=agent, **options).encode()
    except OSError as err:  # base of both requests and urllib errors
        response = getattr(err, "response", None)
        if getattr(response, "status_code", getattr(err, "code", None)) != 404:
            raise
        return None


def random_delay(low, high):
    """Seconds in [low, high], normally distributed around the middle; outliers are redrawn."""
    while not low <= (delay := random.gauss((low + high) / 2, (high - low) / 6)) <= high:
        pass
    return delay


def cached_page(char):
    """The newest cached page of a character, or None."""
    code = f"{ord(char):04X}"
    paths = (SAVED / f"{code}.gz", PAGES / f"{code}.html.gz")
    return max((p for p in paths if p.exists()), key=lambda p: p.stat().st_mtime, default=None)


def keep_page(path, data, record, earlier):
    """Cache a page and return where; a doubtful one never shadows an earlier page."""
    if earlier and problems(record):
        path = CACHE / "rejected" / path.name
    write(path, gzip.compress(data))
    return path


def fetch_txcx(chars, args, progress=None):
    """Yield records from cached pages; download the missing ones, or all with --refresh."""
    pause = unusable = 0
    for char in chars:
        cache = cached_page(char)
        fresh = args.refresh or not cache
        if fresh:
            time.sleep(pause)
            pause = random_delay(args.delay, args.max_delay)
            html = request_page(char, args.agent, progress)
        else:
            html = gzip.decompress(cache.read_bytes()) or None  # empty file: a cached 404
        record = None
        if html is not None:
            if not (record := parse(html)):
                sys.exit(f"{char}: page does not parse (blocked or new layout?), stopping")
            if record["char"] != char:
                print(f"{char}: got the page of {record['char']}, skipped", file=sys.stderr)
                continue
        page = cache
        if fresh and (record or not cache):  # a 404 never replaces a cached page
            page = keep_page(PAGES / f"{ord(char):04X}.html.gz", html or b"", record, cache)
            unusable = unusable + 1 if record and problems(record) and not args.force else 0
            if unusable == MAX_UNUSABLE:
                sys.exit(f"{char}: {unusable} unusable pages in a row (new layout?), stopping")
        if record:
            yield stamp(record, page.stat().st_mtime)
        else:
            print(f"{char}: not on the site", file=sys.stderr)


def fetch_open(chars, _args, progress=None):
    if progress:  # downloading missing data files takes most of the bar, reading them the rest
        span = 0.8 if opendata.missing() else 0.0
        opendata.download_all(lambda fraction: progress(span * fraction, 0.3, "下载数据包"))
        progress(span, 0, "整理数据")
        progress(1.0, PROCESS_SECONDS, "整理数据")
    for record in opendata.fetch(dict.fromkeys(chars)):
        path = CACHE / "records" / f"{record['codepoint']}.json"
        write(path, json.dumps(record, ensure_ascii=False, indent=1).encode())
        yield record


# A new data source: add its generator here and its name to web/app.js and web/store.js.
FETCHERS = {"txcx": fetch_txcx, "open": fetch_open}


def import_page(item):
    """A saved page's record; its download time is the file's modification time."""
    if item == "-":
        data, when = sys.stdin.buffer.read(), time.time()
    else:
        data, when = Path(item).read_bytes(), Path(item).stat().st_mtime
    if not (record := parse(data)):
        sys.exit(f"{item}: not a character page (saved the verification page?)")
    path = SAVED / f"{record['codepoint']}.gz"
    path = keep_page(path, data, record, cached_page(record["char"]))
    os.utime(path, (when, when))  # export.py stamps the record from this
    return stamp(record, when)


def save(records, folder, force=False, live=False):
    """Store the records, each on arrival if `live`; an error or Ctrl-C keeps those received."""
    pending, changes, skipped, received = [], {}, {}, 0

    def flush():
        batch, pending[:] = pending[:], []  # cleared first, so a failed merge is not retried
        changed, held = merge(batch, folder, force)
        changes.update(changed)
        skipped.update(held)

    try:
        for received, record in enumerate(records, 1):
            pending.append(record)
            if live:  # downloads are slow: show each at once
                flush()
            print(f"{received}: {record['char']}", flush=True)
    finally:
        flush()
        report(folder, changes, skipped, reindex(folder) if received else len(load(folder)))


def is_hanzi(char):
    return "\u3400" <= char <= "\u9fff" or char >= "\U00020000"


def split_items(items):
    """Separate page files (- is stdin) from Chinese characters."""
    files, chars = [], []
    for item in items:
        if item == "-" or Path(item).is_file():
            files.append(item)
        elif found := [c for c in item if is_hanzi(c)]:
            chars += found
        else:
            sys.exit(f"{item}: neither a file nor Chinese characters")
    return files, chars


def positive(text):
    if (value := int(text)) < 1:
        raise ValueError
    return value


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("items", nargs="*", default=[], help="characters, page files, or -")
    what.add_argument("-n", "--random", type=positive, metavar="N",
                      help="N random common characters that are not stored yet")
    what.add_argument("--common", action="store_true", help="all common characters")
    parser.add_argument("--refresh", action="store_true",
                        help="download again, also stored characters")
    parser.add_argument("--force", action="store_true",
                        help="store even if fields are missing or the stored record is better")
    parser.add_argument("--source", choices=FETCHERS,
                        help="data source (default: txcx; open with --common)")
    parser.add_argument("--out", type=Path, default=OUT, help="data folder (default: web/data)")
    parser.add_argument("--delay", type=float, default=10.0,
                        help=f"shortest pause between site requests, seconds (min {MIN_DELAY:g})")
    parser.add_argument("--max-delay", type=float,
                        help="longest pause (default: 2 x delay)")
    parser.add_argument("--agent", default=UA, help="User-Agent for site requests")
    args = parser.parse_args(argv)
    args.delay = max(args.delay, MIN_DELAY)
    if args.max_delay is None:
        args.max_delay = 2 * args.delay
    elif args.max_delay < args.delay:
        parser.error(f"--max-delay must be at least the delay ({args.delay:g} s)")
    return args


def run(args):
    files, chars = split_items(args.items)
    if files:  # browser pages are always txcx data
        save(map(import_page, files), args.out / "txcx", args.force)
    if not (chars or args.random or args.common):
        return
    source = args.source or ("open" if args.common else "txcx")
    folder = args.out / source
    have = stored(folder)
    if chars:
        wanted = chars
    elif args.refresh and args.random:
        wanted = sorted(have)
    else:
        wanted = opendata.common_chars()
    todo = [char for char in dict.fromkeys(wanted) if args.refresh or char not in have]
    if chars and (skipped := [char for char in dict.fromkeys(chars) if char not in todo]):
        print(f"already stored: {''.join(skipped)}")
    if args.random:
        todo = random.sample(todo, min(args.random, len(todo)))
    if todo:
        if args.refresh and source == "open":
            for name in opendata.SOURCES:
                opendata.download(name, again=True)
        save(FETCHERS[source](todo, args), folder, args.force, live=source == "txcx")
    else:
        print(f"{folder}: nothing to fetch, {len(load(folder))} characters in store")


def main():
    try:
        run(parse_args())
    except OSError as err:
        sys.exit(f"stopping: {err}")


if __name__ == "__main__":
    main()
