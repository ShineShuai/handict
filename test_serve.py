import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import test_fetch  # noqa: F401  (stands in for txcx.py)
import serve
from test_fetch import not_found, page


class ServeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.sleep = mock.Mock()
        self.site = mock.Mock(side_effect=page)
        for target, value in [("fetch.PAGES", root / "pages"), ("fetch.SAVED", root / "saved"),
                              ("fetch.CACHE", root), ("serve.time.sleep", self.sleep),
                              ("fetch.get_hanzi_page", self.site),
                              ("serve.Handler.log_message", mock.Mock())]:
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        server = serve.make_server(0, ["--delay", "7", "--max-delay", "8"],
                                   [serve.origin_of("https://Name.GitHub.io/handict/")])
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.url = f"http://127.0.0.1:{server.server_port}/api/"

    def post(self, body, **headers):
        """(status, last event, all events): the reply is one JSON object per line."""
        request = urllib.request.Request(
            self.url + "fetch", json.dumps(body).encode(),
            {"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(request) as reply:
                events = [json.loads(line) for line in reply.read().splitlines()]
                return reply.status, events[-1], events
        except urllib.error.HTTPError as error:
            return error.code, None, []

    def call(self, method, path, **headers):
        request = urllib.request.Request(self.url + path, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request) as reply:
                return reply.status, reply.headers.get("Access-Control-Allow-Origin")
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get("Access-Control-Allow-Origin")

    def test_allowed_hosted_page_may_download(self):
        hosted = "https://name.github.io"
        self.assertEqual(self.call("GET", "sources", Origin=hosted), (200, hosted))
        self.assertEqual(self.call("OPTIONS", "fetch", Origin=hosted), (204, hosted))
        self.assertEqual(self.post({"source": "txcx", "char": "朗"}, Origin=hosted)[0], 200)

    def test_other_origins_cannot_read_or_post(self):
        other = "https://evil.example"
        self.assertEqual(self.call("GET", "sources", Origin=other), (200, None))
        self.assertEqual(self.call("OPTIONS", "fetch", Origin=other), (403, None))
        with self.assertRaises(serve.argparse.ArgumentTypeError):
            serve.origin_of("name.github.io")

    def test_lists_sources_and_downloads_with_a_pause_between_requests(self):
        with urllib.request.urlopen(self.url + "sources") as reply:
            self.assertEqual(json.load(reply), {"sources": ["txcx", "open"]})
        for char in "朗明":
            status, last, _ = self.post({"source": "txcx", "char": char})
            self.assertEqual((status, last["record"]["char"]), (200, char))
        waits = [call.args[0] for call in self.sleep.call_args_list if call.args[0]]
        self.assertEqual(len(waits), 1, waits)  # none before the first request
        self.assertTrue(6 < waits[0] <= 8, waits)

    def test_reports_a_character_the_site_lacks_and_errors(self):
        self.site.side_effect = not_found
        self.assertIn("没有这个字", self.post({"source": "txcx", "char": "朗"})[1]["error"])
        self.site.side_effect = lambda *_, **__: "verify you are human"
        self.assertIn("does not parse", self.post({"source": "txcx", "char": "明"})[1]["error"])

    def bars(self, events):
        return [(e["progress"], e["label"]) for e in events if "progress" in e]

    def test_progress_waits_for_the_pause_then_guesses_the_download(self):
        self.post({"source": "txcx", "char": "朗"})
        _, last, events = self.post({"source": "txcx", "char": "明"})
        bars = self.bars(events)
        self.assertEqual([label for _, label in bars], ["排队中", "等待间隔", "下载中"])
        waited, guess = bars[1][0], bars[2][0]
        self.assertTrue(0.6 < waited < 0.95 and guess == serve.END, bars)  # most is the pause
        self.assertTrue(events[1]["seconds"] > 6, events[1])
        self.assertIn("record", last)

    def test_download_reports_its_own_figures_if_txcx_can(self):
        def site(char, *, agent, on_progress=None, **_):
            on_progress(30, 100)
            on_progress(100, 100)
            return page(char)

        self.site.side_effect = site
        self.site.__signature__ = __import__("inspect").signature(site)  # what accepts() reads
        _, last, events = self.post({"source": "txcx", "char": "朗"})
        fractions = [p for p, label in self.bars(events) if label == "下载中"]
        self.assertEqual(fractions, [serve.END, round(0.3 * serve.END, 3), serve.END])
        self.assertIn("record", last)

    def test_rejects_other_sites_and_bad_requests(self):
        good = {"source": "txcx", "char": "朗"}
        for headers in [{"Origin": "https://evil.example"}, {"Host": "evil.example"},
                        {"Content-Type": "text/plain"}]:
            self.assertEqual(self.post(good, **headers)[0], 403, headers)
        for body in [{"source": "x", "char": "朗"}, {"source": "txcx", "char": "../a"}, {}]:
            self.assertEqual(self.post(body)[0], 400, body)
        self.site.assert_not_called()


if __name__ == "__main__":
    unittest.main()
