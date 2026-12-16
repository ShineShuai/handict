#!/usr/bin/env python3
"""HTML of a character page to a JSON record. `./parse.py saved.html` prints it."""
import json
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).parent
BASE = "https://zidian.txcx.com/"
CACHE = ROOT / "cache"
PAGES = CACHE / "pages"
SCHEMA = 1  # record layout version, also in web/parse.js
BLOCK_TAGS = {"p", "div", "li", "br", "tr", "ul", "h1", "h2", "h3", "h4", "h5", "h6"}
LABELS = {
    "繁体": "traditional", "拼音": "pinyin", "注音": "zhuyin", "部首": "radical",
    "部外笔画": "radical_extra", "总笔画": "strokes", "五笔": "wubi", "仓颉": "cangjie",
    "郑码": "zhengma", "四角": "sijiao", "电码": "telegraph", "区码": "quwei",
    "规范编号": "tgh", "统一码": "codepoint", "汉字结构": "structure",
    "汉字组成": "composition", "五行属性": "wuxing", "吉凶寓意": "jixiong",
    "异字体": "variants", "笔顺": "stroke_shapes", "笔顺编号": "stroke_order",
    "笔顺读写": "stroke_names", "是否常用": "frequency", "汉字部件构造": "components",
    "首尾分解查字": "decomposition",
}
LABEL_RE = re.compile(f"({'|'.join(sorted(LABELS, key=len, reverse=True))})[：:]")
HEADING_RE = re.compile(
    r"^[ \t]*(基本字义|基本词义|词性变化|网络释义|康熙字典|说文解字(?:/注解说明)?"
    r"|音韵参考|方言|.字组词(?:更多)?|英文翻译|常用汉字查询)[ \t]*$",
    re.MULTILINE,
)
CANONICAL_RE = re.compile(r'rel="canonical" href="(https://zidian\.txcx\.com/[\w.-]+)"')
CHAR_LISTS = {"traditional", "variants"}
MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")


class _Page(HTMLParser):
    """Collect visible text (newline per block element) and links with their text."""

    def __init__(self):
        super().__init__()
        self.text, self.links = [], []
        self._in_link, self._skip = False, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "a" and (href := dict(attrs).get("href")):
            self.links.append([href, ""])
            self._in_link = True
        elif tag in BLOCK_TAGS:
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        elif tag == "a":
            self._in_link = False
        elif tag == "span":  # adjacent tags are separate words
            self.text.append(" ")
        elif tag in BLOCK_TAGS:
            self.text.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._in_link:
            self.links[-1][1] += data


def extract(html):
    page = _Page()
    page.feed(html.decode("utf-8", "replace").replace("\r", ""))
    return "".join(page.text), page.links


def _cjk(text):
    return [c for c in text if "\u3400" <= c <= "\u9fff" or c >= "\U00020000"
            or "\uf900" <= c <= "\ufaff"]  # compatibility ideographs


def _lines(text):
    return "\n".join(line for raw in text.split("\n") if (line := raw.strip()))


def _number(text):
    match = re.match(r"\d+", text or "")
    return int(match[0]) if match else None


def stamp(record, timestamp):
    """Add the layout version and when the record's data was downloaded (UTC)."""
    record["schema"] = SCHEMA
    record["fetched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp))
    return record


def parse(html):
    """Return the record of one character page, or None if it is not one."""
    source = html.decode("utf-8", "replace").replace("\r", "")
    if source.lstrip().startswith("<"):
        text, links = extract(html)
    else:
        text = MD_LINK_RE.sub(r"\1", source)
        links = [(href, name) for name, href in MD_LINK_RE.findall(source)]
    head, *rest = HEADING_RE.split(text)
    marks = list(LABEL_RE.finditer(head))
    record = {}
    for mark, following in zip(marks, [*marks[1:], None]):
        key = LABELS[mark[1]]
        segment = head[mark.end():following.start() if following else None].strip()
        value = _cjk(segment) if key in CHAR_LISTS else segment.partition("\n")[0].strip()
        if key == "frequency":  # several tags; the next label's "X字" prefix trails them
            value = " ".join(re.sub(r"\n\s*.字$", "", segment).split())
        record.setdefault(key, value)
    if not re.fullmatch(r"[0-9A-F]{4,5}", record.get("codepoint", "")):
        return None

    sections = {
        name.partition("/")[0]: _lines(body) for name, body in zip(rest[::2], rest[1::2])
    }
    sections.pop("常用汉字查询", None)
    english = sections.pop("英文翻译", None)
    copied = " ".join(v for k, v in sections.items() if "字组词" in k).split()
    sections = {k: v for k, v in sections.items() if "字组词" not in k}

    record["char"] = chr(int(record["codepoint"], 16))
    record["pinyin"] = [p for p in re.split(r"[,，、\s]+", record.get("pinyin", "")) if p]
    record["radical"] = record.get("radical", "").removesuffix("部") or None
    record["wuxing"] = record.get("wuxing", "").removeprefix("属") or None
    for key in ("strokes", "radical_extra"):
        record[key] = _number(record.get(key))
    record["words"] = [name.strip() for href, name in links if "/zuci-ciyu-" in href] or [
        word for word in copied if len(word) > 1
    ]
    record["source"] = "page"
    if match := CANONICAL_RE.search(source):
        record["url"] = match[1]
    record["sections"] = sections
    record["english"] = english
    return record


if __name__ == "__main__":
    for name in sys.argv[1:]:
        record = parse(Path(name).read_bytes())
        print(json.dumps(record, ensure_ascii=False, indent=2))
