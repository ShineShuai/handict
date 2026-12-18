"""web/filters.js under node: what each filter reads from a record."""
import json
import shutil
import subprocess
import unittest

from parse import ROOT

SCRIPT = """
import { readFileSync } from "node:fs";
const source = readFileSync("web/filters.js", "utf8");
const f = await import("data:text/javascript," + encodeURIComponent(source));
const { entry, keys } = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify({
  values: Object.fromEntries(keys.map((key) => [key, f.valuesOf(entry, key)])),
  levels: ["1", "3500", "3501", "6501", "8106", "", null].map(f.levelOf),
  tones: ["mā", "má", "mǎ", "mà", "ma", "lǜ", "ma3"].map(f.toneOf),
  sorted: [f.sortValues("level", ["三级", "一级", "二级"]), f.sortValues("strokes", ["10", "9"])],
}));
"""


@unittest.skipUnless(shutil.which("node"), "needs node")
class FiltersTest(unittest.TestCase):
    def test_values(self):
        entry = {"pinyin": ["lè", "yuè", "lè"], "strokes": 5, "tgh": "398", "jixiong": "吉",
                 "frequency": "最常用字常用字现通表标准字体 次常用字 GBK"}
        keys = ["tone", "strokes", "level", "frequency", "jixiong", "wuxing"]
        output = subprocess.run(
            ["node", "--input-type=module", "-e", SCRIPT], cwd=ROOT, check=True,
            input=json.dumps({"entry": entry, "keys": keys}),
            capture_output=True, encoding="utf-8").stdout
        result = json.loads(output)
        self.assertEqual(result["values"], {
            "tone": ["4"], "strokes": ["5"], "level": ["一级"], "jixiong": ["吉"], "wuxing": [],
            "frequency": ["最常用字", "常用字", "现通表", "标准字体", "次常用字", "GBK"],
        })
        self.assertEqual(result["levels"], ["一级", "一级", "二级", "三级", None, None, None])
        self.assertEqual(result["tones"], ["1", "2", "3", "4", "5", "4", "3"])
        self.assertEqual(result["sorted"], [["一级", "二级", "三级"], ["9", "10"]])


@unittest.skipUnless(shutil.which("node"), "needs node")
class HelperTest(unittest.TestCase):
    def test_address(self):
        script = """
import { readFileSync } from "node:fs";
const source = readFileSync("web/helper.js", "utf8");
const h = await import("data:text/javascript," + encodeURIComponent(source));
console.log(JSON.stringify(JSON.parse(readFileSync(0, "utf8")).map(h.helperAddress)));
"""
        cases = {"8001": "http://localhost:8001", "localhost:8000": "http://localhost:8000",
                 "http://127.0.0.1:9000/x": "http://127.0.0.1:9000", "https://localhost:1": None,
                 "http://evil.example": None, "localhost.evil.example": None, "a b": None}
        output = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=ROOT, check=True,
            input=json.dumps(list(cases)), capture_output=True, encoding="utf-8").stdout
        self.assertEqual(json.loads(output), list(cases.values()))


@unittest.skipUnless(shutil.which("node"), "needs node")
class StreamTest(unittest.TestCase):
    def test_reads_lines_split_anywhere(self):
        script = """
import { readFileSync } from "node:fs";
const source = readFileSync("web/helper.js", "utf8");
const h = await import("data:text/javascript," + encodeURIComponent(source));
const bytes = new TextEncoder().encode(readFileSync(0, "utf8"));
const parts = [bytes.slice(0, 20), bytes.slice(20, 21), bytes.slice(21)]; // inside a character
globalThis.fetch = async () => new Response(new ReadableStream({
  start(controller) { parts.forEach((p) => controller.enqueue(p)); controller.close(); },
}));
const events = [];
const record = await h.fetchRecord("", "txcx", "朗", (e) => events.push(e.label));
console.log(JSON.stringify({ record, events }));
"""
        body = ('{"progress":0.5,"seconds":2,"label":"等待间隔"}\n'
                '{"progress":0.9,"seconds":1,"label":"下载中"}\n{"record":{"char":"朗"}}')
        output = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=ROOT, check=True, input=body,
            capture_output=True, encoding="utf-8").stdout
        self.assertEqual(json.loads(output),
                         {"record": {"char": "朗"}, "events": ["等待间隔", "下载中"]})


if __name__ == "__main__":
    unittest.main()
