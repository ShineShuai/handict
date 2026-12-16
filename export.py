#!/usr/bin/env python3
"""The web app's data folder: <out>/<source>/c/<shard>.json plus files derived from the shards.

merge() never removes a record, and replaces one only if conflict() allows it. Run as a script to
merge everything cached into the folder, e.g. after a parser change; --rebuild replaces the folder
by one built from the cache only, keeping the old one as <source>.bak-<time>.
"""
import argparse
import gzip
import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from parse import BASE, CACHE, LABELS, PAGES, ROOT, parse, stamp

SAVED = CACHE / "saved"  # pages imported from the browser
OUT = ROOT / "web" / "data"
SHARD_BITS = 8  # 256 code points per record file
REQUIRED = ("pinyin", "radical", "strokes", "structure")
INDEX_KEYS = (
    "char", "traditional", "variants", "pinyin", "radical", "radical_extra", "strokes",
    "structure", "wuxing", "jixiong", "stroke_order", "wubi", "cangjie", "sijiao",
    "components",
)
CORE = {"pinyin": list, "radical": str, "strokes": int}  # no usable record lacks these
HARMLESS = {"url", "source"}  # a newer record may drop these
EMPTY = (None, "", [], {})


def check(record):
    issues = [f"缺少{key}" for key in REQUIRED if not record.get(key)]
    order, strokes = record.get("stroke_order"), record.get("strokes")
    if order and strokes and len(order) != strokes:
        issues.append("笔顺编号长度与总笔画不符")
    if not record.get("sections"):
        issues.append("没有释义")
    return issues


def problems(record):
    """Fields a usable record can't lack: missing, empty or of the wrong type."""
    bad = [key for key, kind in CORE.items()
           if not (isinstance(record.get(key), kind) and record.get(key))]
    if record.get("source") == "page" and not any(record.get("sections", {}).values()):
        bad.append("sections")
    return bad


def filled(record):
    """Names of the non-empty fields; sections count one by one."""
    parts = {f"sections.{name}": body for name, body in record.get("sections", {}).items()}
    return {key for key, value in {**record, **parts}.items() if value not in EMPTY}


def conflict(old, new):
    """Why new must not replace old (which may be None), or None. Mirrored in web/store.js."""
    if bad := problems(new):
        return f"missing {', '.join(bad)}"
    if old is None or is_sample(old):
        return None
    if is_sample(new):
        return "only a sample"
    if new.get("schema", 0) < old.get("schema", 0):
        return "older schema"
    if new.get("fetched_at", "") < old.get("fetched_at", ""):
        return "older download"
    if lost := filled(old) - filled(new) - HARMLESS:
        return f"would empty {', '.join(sorted(lost))}"
    return None


def content(record):
    """A record without its stamps."""
    return {k: v for k, v in (record or {}).items() if k not in ("schema", "fetched_at")}


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write(path, data):
    """Atomic, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def shard_path(folder, char):
    return folder / "c" / f"{ord(char) >> SHARD_BITS:X}.json"


def read_shard(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def is_sample(record):
    return record.get("source", "").startswith("sample")


def load(folder):
    """All records of a source's folder by character."""
    return {char: record for path in (folder / "c").glob("*.json")
            for char, record in read_shard(path).items()}


def stored(folder):
    """Characters a source's folder already has; excerpted samples don't count."""
    return {char for char, record in load(folder).items() if not is_sample(record)}


def merge(records, folder, force=False, dry_run=False):
    """Add records, or replace stored ones where conflict() allows it (or with force).

    Returns ({char: "added" | "updated"}, {char: why it was skipped})."""
    shards = defaultdict(list)
    for record in records:
        shards[shard_path(folder, record["char"])].append(record)
    changes, skipped = {}, {}
    for path, new in shards.items():
        before = read_shard(path)
        items = dict(before)
        for record in new:
            char = record["char"]
            reason = conflict(items.get(char), record)
            if reason and (is_sample(record) or not force):  # a sample never wins
                if not is_sample(record):
                    skipped[char] = reason
                continue
            items[char] = record
            skipped.pop(char, None)
            if content(record) != content(before.get(char)):
                changes[char] = "updated" if char in before else "added"
        if items != before and not dry_run:
            # one record per line keeps diffs readable
            body = ",\n".join(f"{dumps(c)}:{dumps(r)}" for c, r in sorted(items.items()))
            write(path, f"{{\n{body}\n}}\n".encode())
    return changes, skipped


def report(title, changes, skipped, total):
    print(f"{title}: {len(changes)} added or updated, {len(skipped)} skipped, "
          f"{total} characters in store")
    for kind in ("added", "updated"):
        if chars := "".join(c for c, k in changes.items() if k == kind):
            print(f"  {kind}: {chars[:60]}{'…' if len(chars) > 60 else ''}")
    for char, reason in skipped.items():
        print(f"  skipped {char}: {reason}")


def reindex(folder):
    """Rebuild index.json, text.json and meta.json from all shards; return the record count."""
    keys = [*LABELS.values(), "words", "english", "sections"]
    coverage = Counter(dict.fromkeys(keys, 0))
    rows, texts = [], {}
    for path in sorted((folder / "c").glob("*.json")):
        for char, record in read_shard(path).items():
            coverage.update(k for k in keys if record.get(k) not in (None, "", [], {}))
            rows.append([record.get(key) for key in INDEX_KEYS] + [check(record)])
            meaning = record.get("sections", {}).get("基本字义"), record.get("english")
            texts[char] = " ".join(filter(None, meaning))
    strokes = INDEX_KEYS.index("strokes")
    rows.sort(key=lambda row: (row[strokes] or 0, row[0]))
    files = {
        "index": {"keys": [*INDEX_KEYS, "issues"], "rows": rows},
        "text": texts,
        "meta": {"shardBits": SHARD_BITS, "coverage": coverage},
    }
    for name, value in files.items():
        write(folder / f"{name}.json", dumps(value).encode())
    return len(rows)


def open_records():
    for path in sorted((CACHE / "records").glob("*.json")):
        yield json.loads(path.read_text(encoding="utf-8"))


def txcx_records():
    """The sample and the cached pages."""
    for path in sorted((ROOT / "samples").glob("*.json")):
        yield json.loads(path.read_text(encoding="utf-8"))
    pages = [*PAGES.glob("hanzi-xi*.html.gz"), *PAGES.glob("[0-9A-F]*.html.gz")]
    for path in [*sorted(pages), *sorted(SAVED.glob("*.gz"))]:
        if data := gzip.decompress(path.read_bytes()):  # empty: the page was a 404
            if record := parse(data):
                if path.name.startswith("hanzi-xi"):  # named after its URL
                    record["url"] = BASE + path.name.removesuffix(".gz")
                yield stamp(record, path.stat().st_mtime)
            else:
                print(f"unparsed: {path.name}", file=sys.stderr)


SOURCES = {"txcx": txcx_records, "open": open_records}  # web/app.js lists the same names


def oldest_first(records):
    return sorted(records, key=lambda record: record.get("fetched_at", ""))


def export(out=OUT, force=False, dry_run=False):
    """Merge everything cached into <out>/<source>."""
    for name, records in SOURCES.items():
        folder = out / name
        changes, skipped = merge(oldest_first(records()), folder, force, dry_run)
        if dry_run:  # the count a real run would leave
            total = len(load(folder)) + list(changes.values()).count("added")
        else:
            total = reindex(folder)
        report(f"{folder}{' (dry run)' if dry_run else ''}", changes, skipped, total)


def rebuild(out=OUT, force=False, dry_run=False):
    """Swap each source folder for one built from the cache, unless that loses data."""
    suffix = time.strftime("bak-%Y%m%d-%H%M%S")
    for name, records in SOURCES.items():
        folder, fresh = out / name, out / f"{name}.new"
        shutil.rmtree(fresh, ignore_errors=True)  # left over from an interrupted run
        merge(oldest_first(records()), fresh, force)
        built, lost, current = load(fresh), {}, load(folder)
        for char, old in current.items():
            if char not in built:
                lost[char] = "not in cache or unusable"
            elif built[char] != old and (reason := conflict(old, built[char])):
                lost[char] = reason
        print(f"{folder}: {len(built)} records rebuilt, {len(lost)} would be lost")
        for char, reason in list(lost.items())[:20]:
            print(f"  {char}: {reason}")
        if dry_run or (lost and not force):
            shutil.rmtree(fresh, ignore_errors=True)
            hint = "" if dry_run else " (--force replaces it anyway)"
            print(f"  unchanged, {len(current)} characters in store{hint}")
            continue
        reindex(fresh)
        if folder.exists():
            folder.rename(out / f"{name}.{suffix}")
            print(f"  old data kept in {name}.{suffix}")
        fresh.rename(folder)
        print(f"  {len(built)} characters in store")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT, help="data folder (default: web/data)")
    parser.add_argument("--rebuild", action="store_true", help="build from the cache only")
    parser.add_argument("--force", action="store_true", help="replace even if data is lost")
    parser.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    args = parser.parse_args()
    (rebuild if args.rebuild else export)(args.out, args.force, args.dry_run)
