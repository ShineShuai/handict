"""Golden tests: testdata/<page> must parse to <page>.json, in Python and in the web app.

To add a real page, save it into testdata/ and run `python3 test_golden.py --update`;
check the new .json by eye before committing.
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from export import conflict
from parse import ROOT, parse

PAGES = sorted(p for p in (ROOT / "testdata").glob("*") if p.suffix in (".html", ".txt"))
# Node has no DOMParser, so the web parser is checked on copied-text pages only.
NODE_SCRIPT = """
import { readFileSync } from "node:fs";
const load = (name) => import("data:text/javascript," + encodeURIComponent(
  readFileSync(name, "utf8")));
const { parsePage } = await load("web/parse.js");
const { conflict } = await load("web/store.js");
const { pages, cases } = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify({
  records: pages.map((name) => parsePage(readFileSync(name, "utf8"))),
  reasons: cases.map(([old, record]) => conflict(old, record)),
}));
"""


def expected(page):
    return json.loads(Path(f"{page}.json").read_text(encoding="utf-8"))


class GoldenTest(unittest.TestCase):
    def test_python_parser(self):
        for page in PAGES:
            with self.subTest(page.name):
                self.assertEqual(parse(page.read_bytes()), expected(page))

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_web_parser_and_rules_agree(self):
        texts = [p for p in PAGES if p.suffix == ".txt"]
        old = {"char": "朗", "source": "page", "pinyin": ["x"], "radical": "月", "strokes": 1,
               "sections": {"a": "1", "b": "2"}, "fetched_at": "2", "schema": 1, "words": ["w"]}
        cases = [[None, old], [old, old], [old, {**old, "fetched_at": "1"}],
                 [old, {**old, "schema": 0}], [old, {**old, "words": []}],
                 [old, {**old, "sections": {"a": "1"}}], [old, {**old, "strokes": None}],
                 [old, {**old, "pinyin": "x"}], [old, {**old, "source": "sample"}]]
        output = subprocess.run(
            ["node", "--input-type=module", "-e", NODE_SCRIPT], cwd=ROOT, check=True,
            input=json.dumps({"pages": [str(p) for p in texts], "cases": cases}),
            capture_output=True, encoding="utf-8").stdout
        result = json.loads(output)
        self.assertEqual(result["reasons"], [conflict(*case) for case in cases])
        for page, record in zip(texts, result["records"]):
            with self.subTest(page.name):
                record.pop("schema"), record.pop("fetched_at"), record.pop("source")
                wanted = expected(page)
                wanted.pop("source")
                self.assertEqual(record, wanted)


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        for page in PAGES:
            text = json.dumps(parse(page.read_bytes()), ensure_ascii=False, indent=1)
            Path(f"{page}.json").write_text(text + "\n", encoding="utf-8")
    else:
        unittest.main()
