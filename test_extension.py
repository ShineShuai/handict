"""The browser extension (extension/) under node, with a fake txcx site and a fake `chrome`."""
import json
import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from parse import ROOT

EXT = ROOT / "extension"
CHAR_PAGE = "<html><body><div>拼音：lǎng</div><div>统一码：6717</div></body></html>"
RESULTS = '<html><body><a href="hanzi-xi4e9c.html">列</a></body></html>'


class FakeTxcx(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, body="", location=None):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        char = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())["q"][0]
        pages = {"朗": (302, "", "/hanzi-xi6717.html"),
                 "验": (200, "<title>安全验证</title>", None),
                 "列": (200, RESULTS, None), "无": (404, "", None),
                 "乱": (200, "<p>?</p>", None)}
        self.reply(*pages[char])

    def do_GET(self):
        self.reply(200, CHAR_PAGE)


def node(script, payload=None):
    program = f'import {{ pathToFileURL }} from "node:url";\n' \
              f'const load = (name) => import(pathToFileURL("{EXT}/" + name).href);\n{script}'
    done = subprocess.run(["node", "--input-type=module", "-e", program], cwd=ROOT,
                          input=json.dumps(payload), capture_output=True, encoding="utf-8")
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


FAKE_CHROME = """
const store = (data = {}) => ({
  get: async (defaults) => ({ ...defaults, ...data }),
  set: async (values) => Object.assign(data, values),
});
"""


@unittest.skipUnless(shutil.which("node"), "needs node")
class ExtensionTest(unittest.TestCase):
    def test_manifest_asks_for_little(self):
        manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(manifest["host_permissions"], ["https://zidian.txcx.com/*"])
        self.assertNotIn("content_scripts", manifest)  # only on pages the user enables
        self.assertNotIn("<all_urls>", json.dumps(manifest))
        for name in [manifest["background"]["service_worker"],
                     manifest["action"]["default_popup"], "content.js"]:
            self.assertTrue((EXT / name).exists(), name)

    def test_delays_are_normal_within_the_range(self):
        result = node("""
const { randomDelay } = await load("pacing.js");
const samples = Array.from({ length: 4000 }, () => randomDelay(10, 20));
console.log(JSON.stringify({ low: Math.min(...samples), high: Math.max(...samples),
  mean: samples.reduce((a, b) => a + b) / samples.length, same: randomDelay(7, 7) }));
""")
        self.assertTrue(10 <= result["low"] and result["high"] <= 20, result)
        self.assertAlmostEqual(result["mean"], 15, delta=0.3)
        self.assertEqual(result["same"], 7)

    def test_gets_the_page_the_way_the_search_form_does(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeTxcx)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        result = node(f"""
const {{ getPage }} = await load("txcx.js");
const site = "http://127.0.0.1:{server.server_port}/";
const out = {{}};
for (const char of "朗列验无乱") {{
  const fractions = [];
  try {{ out[char] = (await getPage(char, (f) => fractions.push(f), site)).includes("统一码"); }}
  catch (error) {{ out[char] = error.code; }}
  if (fractions.length) out[char + "bytes"] = fractions.at(-1);
}}
console.log(JSON.stringify(out));
""")
        self.assertEqual(result["朗"], True)  # redirected to the character page
        self.assertEqual(result["列"], True)  # took the first link of a result list
        self.assertEqual((result["验"], result["无"], result["乱"]),
                         ("verify", "missing", "layout"))
        self.assertEqual(result["朗bytes"], 1)

    def test_download_waits_for_the_pause_and_reports_figures(self):
        result = node(FAKE_CHROME + """
const { download } = await load("download.js");
let clock = 1_000_000;
const slept = [];
const deps = { storage: store(), now: () => clock, random: () => 0.5,
  sleep: async (ms) => { slept.push(ms); clock += ms; },
  page: async (char, onBytes) => { onBytes(0.5); clock += 1500; return "<html>" + char; } };
const run = async (char) => {
  const events = [];
  const html = await download(char, (e) => events.push(e), deps);
  return { html, events };
};
console.log(JSON.stringify({ first: await run("朗"), second: await run("明"), slept }));
""")
        first, second = result["first"], result["second"]
        self.assertEqual(first["events"][0], {"progress": 0.95, "seconds": 2, "label": "下载中"})
        self.assertEqual(first["events"][1]["progress"], 0.475)  # half the bytes
        waits = [e for e in second["events"] if e.get("label") == "等待间隔"]
        self.assertEqual(len(waits), 1)
        self.assertAlmostEqual(waits[0]["seconds"], 13.04, delta=0.01)
        self.assertTrue(0.85 < waits[0]["progress"] < 0.9, waits)  # most of the time is the pause
        self.assertEqual(len(result["slept"]), 2)  # in steps below 10 s
        self.assertEqual(second["html"], "<html>明")

    def test_relay_connects_page_and_extension(self):
        result = node("""
import { readFileSync } from "node:fs";
const source = readFileSync(new URL("content.js", pathToFileURL("%s/")), "utf8");
const handlers = [], posted = [], ports = [];
const win = { addEventListener: (t, f) => handlers.push(f),
  postMessage: (data, origin) => posted.push({ data, origin }) };
const chrome = { runtime: { getManifest: () => ({ version: "1.2.3" }),
  connect: () => { const port = { sent: [], listeners: [], closed: false, gone: [],
    onMessage: { addListener: (f) => port.listeners.push(f) },
    onDisconnect: { addListener: (f) => port.gone.push(f) },
    postMessage: (m) => port.sent.push(m), disconnect: () => { port.closed = true; } };
    ports.push(port); return port; } } };
const doc = { documentElement: { dataset: {} } };
const location = { origin: "https://me.github.io" };
new Function("window", "document", "chrome", "location", source)(win, doc, chrome, location);
const ask = (origin, id, source = win) => handlers[0]({ source, origin,
  data: { type: "handict:request", id, char: "朗" } });
ask("https://evil.example", 1);
ask("https://me.github.io", 2, {});
ask("https://me.github.io", 3);
ports[0].listeners[0]({ progress: 0.5, seconds: 1, label: "下载中" });
ports[0].listeners[0]({ html: "<p>" });
ask("https://me.github.io", 4);
ports[1].gone[0]();
console.log(JSON.stringify({
  mark: doc.documentElement.dataset.handictExtension, ports: ports.length,
  sent: ports[0].sent, closed: ports[0].closed, posted: posted.map((p) => p.data),
  origins: [...new Set(posted.map((p) => p.origin))],
}));
""" % EXT)
        self.assertEqual((result["mark"], result["ports"]), ("1.2.3", 2))  # strangers ignored
        self.assertEqual(result["sent"], [{"char": "朗"}])
        self.assertTrue(result["closed"])
        self.assertEqual(result["origins"], ["https://me.github.io"])
        replies = [p for p in result["posted"] if p["type"] == "handict:reply"]
        self.assertEqual([(p["id"], list(p)[2]) for p in replies],
                         [(3, "progress"), (3, "html"), (4, "error")])
        self.assertEqual(result["posted"][0]["type"], "handict:hello")

    def test_sites_are_enabled_and_removed_by_pattern(self):
        result = node("""
const calls = [];
const data = {};
const registered = [];
globalThis.chrome = {
  permissions: { request: async ({ origins }) => origins[0] !== "https://no.example/*",
    remove: async () => calls.push("remove") },
  scripting: { getRegisteredContentScripts: async ({ ids }) =>
      registered.filter((s) => ids.includes(s.id)),
    registerContentScripts: async (scripts) => registered.push(...scripts),
    unregisterContentScripts: async () => { registered.length = 0; },
    executeScript: async ({ target }) => calls.push(target.tabId) },
  storage: { local: { get: async (d) => ({ ...d, ...data }),
    set: async (v) => Object.assign(data, v) } },
};
const { enable, disable, enabledSites } = await load("sites.js");
const out = {};
out.denied = await enable("https://no.example/", 1);
out.first = await enable("http://localhost:8765/app", 7);
out.again = await enable("http://localhost:9000/", 8);
out.sites = await enabledSites();
out.registered = registered.map((s) => [s.id, s.matches, s.runAt]);
await disable("http://localhost/*");
out.after = await enabledSites();
out.calls = calls;
console.log(JSON.stringify(out));
""")
        self.assertEqual((result["denied"], result["first"], result["again"]), (False, True, True))
        self.assertEqual(result["sites"], ["http://localhost/*"])  # one pattern for every port
        self.assertEqual(result["registered"], [
            ["handict:http://localhost/*", ["http://localhost/*"], "document_start"]])
        self.assertEqual((result["after"], result["calls"]), ([], [7, 8, "remove"]))

    def test_page_side_asks_the_relay_and_reads_its_replies(self):
        result = node("""
const listeners = [];
globalThis.location = { origin: "https://me.github.io" };
globalThis.window = { addEventListener: (t, f) => listeners.push(f),
  removeEventListener: (t, f) => listeners.splice(listeners.indexOf(f), 1),
  postMessage: (data) => queueMicrotask(() => listeners.slice().forEach((f) =>
    f({ source: window, origin: location.origin, data }))) };
const { readFileSync } = await import("node:fs");
const source = readFileSync("web/helper.js", "utf8");
const h = await import("data:text/javascript," + encodeURIComponent(source));
// a stand-in for the relay: answers every request
listeners.push(({ data }) => {
  if (data?.type !== "handict:request") return;
  const reply = (extra) => window.postMessage({ type: "handict:reply", id: data.id, ...extra });
  window.postMessage({ type: "handict:reply", id: "someone else", html: "WRONG" });
  reply({ progress: 0.4, seconds: 2, label: "等待间隔" });
  if (data.char === "无") reply({ error: "官网没有这个字", code: "missing" });
  else reply({ html: "<p>" + data.char });
});
const labels = [];
const html = await h.extensionPage("朗", (e) => labels.push(e.label));
const error = await h.extensionPage("无").catch((e) => e.message);
console.log(JSON.stringify({ html, labels, error, left: listeners.length }));
""")
        self.assertEqual(result, {"html": "<p>朗", "labels": ["等待间隔"],
                                  "error": "官网没有这个字", "left": 1})


if __name__ == "__main__":
    unittest.main()
