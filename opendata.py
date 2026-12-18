"""Records for single characters, built from open data (downloaded once to cache/open)."""
import gzip
import io
import json
import lzma
import re
import time
import unicodedata
import urllib.request
import zipfile

from parse import CACHE, stamp

RAW = "https://raw.githubusercontent.com/"
SOURCES = {
    "Unihan.zip": "https://www.unicode.org/Public/UCD/latest/ucd/Unihan.zip",
    "cedict.gz": "https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz",
    "moe.json.xz": RAW + "g0v/moedict-data/master/dict-revised.json.xz",  # CC BY-ND 3.0 TW
    "wubi.yaml": RAW + "rime/rime-wubi/master/wubi86.dict.yaml",
    "stroke.yaml": RAW + "rime/rime-stroke/master/stroke.dict.yaml",
    "ids.txt": RAW + "cjkvi/cjkvi-ids/master/ids.txt",
}
NAMES = "左右 上下 左中右 上中下 全包围 上三包围 下三包围 左三包围 左上包围 右上包围 左下包围 镶嵌"
STRUCTURES = dict(zip("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻", NAMES.split()))
STROKES = str.maketrans("hspnz", "12345")


def download(name, again=False, hook=None):
    path = CACHE / "open" / name
    if again or not path.exists():
        print(f"downloading {name}", flush=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(name + ".tmp")
        urllib.request.urlretrieve(SOURCES[name], tmp, hook)
        if path.exists():
            path.replace(path.with_name(name + ".bak"))
        tmp.replace(path)
    return path


def missing():
    """The data files that are not downloaded yet."""
    return [name for name in SOURCES if not (CACHE / "open" / name).exists()]


def download_all(progress):
    """Download the missing files; progress(fraction of all of them), at most 4 times a second."""
    names = missing()
    for number, name in enumerate(names):
        last = 0.0

        def hook(blocks, size, total, number=number):
            nonlocal last
            done = min(1.0, blocks * size / total) if total > 0 else 0.0
            if done < 1.0 and time.monotonic() - last < 0.25:
                return
            last = time.monotonic()
            progress((number + done) / len(names))

        download(name, hook=hook)
        progress((number + 1) / len(names))


def unihan_rows():
    """Yield [code point, field, value]."""
    with zipfile.ZipFile(download("Unihan.zip")) as archive:
        for name in archive.namelist():
            for line in io.TextIOWrapper(archive.open(name), "utf-8"):
                if line.startswith("U+"):
                    yield line.rstrip("\n").split("\t", 2)


def unihan(chars):
    wanted = {f"U+{ord(c):04X}": c for c in chars}
    fields = {c: {} for c in chars}
    for code, key, value in unihan_rows():
        if code in wanted:
            fields[wanted[code]][key] = value
    return fields


def common_chars():
    """The characters of 通用规范汉字表."""
    return [chr(int(code[2:], 16)) for code, key, _ in unihan_rows() if key == "kTGH"]


def columns(name, chars, key):
    """char -> the columns following it in a tab separated file."""
    found = {c: [] for c in chars}
    with download(name).open(encoding="utf-8") as lines:
        for line in lines:
            parts = line.rstrip("\n").split("\t")
            if len(parts) > key + 1 and parts[key] in found:
                found[parts[key]].append(parts[key + 1:])
    return found


def words(chars, limit=80):
    found = {c: {} for c in chars}
    with gzip.open(download("cedict.gz"), "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("#"):
                continue
            traditional, simplified, _ = line.split(" ", 2)
            for char in set(simplified + traditional) & found.keys():
                word = simplified if char in simplified else traditional
                if char in word and len(word) > 1 and len(found[char]) < limit:
                    found[char][word] = None
    return {c: list(items) for c, items in found.items()}


def definitions(titles):
    with lzma.open(download("moe.json.xz"), "rt", encoding="utf-8") as file:
        return {e["title"]: e for e in json.load(file) if e["title"] in titles}


def meaning(heteronyms):
    lines = []
    for reading in heteronyms:
        lines.append(f"{reading.get('pinyin', '')} {reading.get('bopomofo', '')}".strip())
        for number, item in enumerate(reading.get("definitions", []), 1):
            lines.append(f"{number}. {item.get('def', '')}")
            lines += item.get("example", []) + item.get("quote", [])
    return "\n".join(lines)


def refs(value):
    """'U+9054<kMatthews U+...' -> characters."""
    return [chr(int(ref.split("<")[0][2:], 16)) for ref in value.split()]


def shape(alternatives):
    """Structure and components from IDS, preferring forms without unencoded parts."""
    forms = [re.sub(r"\[.*?\]", "", form) for row in alternatives for form in row]
    if not forms:
        return None, None
    best = min(forms, key=lambda f: bool(re.search("[①-⑳]", f)))
    if best[0] not in STRUCTURES:
        return "单一结构", best
    return f"{STRUCTURES[best[0]]}结构", best[1:]


def fetch(chars):
    """Yield one record per character known to Unihan."""
    info, terms = unihan(chars), words(chars)
    wubi, strokes = columns("wubi.yaml", chars, 0), columns("stroke.yaml", chars, 0)
    ids = columns("ids.txt", chars, 1)
    traditional = {
        c: [t for t in refs(info[c].get("kTraditionalVariant", "")) if t != c] for c in chars
    }
    moe = definitions({t for c in chars for t in [c, *traditional[c]]})
    downloaded = max(download(name).stat().st_mtime for name in SOURCES)
    for char in chars:
        data = info[char]
        if not data:
            print(f"{char}: not in Unihan")
            continue
        radical, _, extra = data.get("kRSUnicode", "").partition(" ")[0].partition(".")
        number = radical.strip("'")
        total = int(data.get("kTotalStrokes", "0").split()[0])
        orders = [row[0].translate(STROKES) for row in strokes[char]]
        readings = [h for t in [char, *traditional[char]] for h in moe.get(t, {}).get("heteronyms", [])]
        structure, components = shape(ids[char])
        sections = {"基本字义": meaning(readings)}
        if cantonese := data.get("kCantonese"):
            sections["方言"] = f"粤语：{cantonese}"
        yield stamp({
            "char": char, "codepoint": f"{ord(char):04X}", "source": "open data",
            "traditional": traditional[char],
            "variants": refs(f"{data.get('kZVariant', '')} {data.get('kSemanticVariant', '')}"),
            "pinyin": data.get("kMandarin", "").split(),
            "zhuyin": " ".join(h.get("bopomofo", "") for h in readings),
            "radical": unicodedata.normalize("NFKC", chr(0x2EFF + int(number))) if number else None,
            "radical_extra": moe.get(char, {}).get("non_radical_stroke_count",
                                                   int(extra) if extra else None),
            "strokes": total or None,
            "wubi": max((row[0] for row in wubi[char]), key=len, default="").upper(),
            "cangjie": data.get("kCangjie"), "sijiao": data.get("kFourCornerCode", "").replace(".", ""),
            "telegraph": data.get("kMainlandTelegraph"), "quwei": data.get("kGB0"),
            "tgh": data.get("kTGH", "").rpartition(":")[2],
            "structure": structure, "components": components,
            "stroke_order": next((o for o in orders if len(o) == total), None),
            "words": terms[char], "english": data.get("kDefinition"), "sections": sections,
        }, downloaded)
