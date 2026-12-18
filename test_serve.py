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
        request = urllib.request.Request(
            self.url + "fetch", json.dumps(body).encode(),
            {"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(request) as reply:
                return reply.status, json.load(reply)
        except urllib.error.HTTPError as error:
            body = error.read()
            return error.code, json.loads(body) if body.startswith(b"{") else None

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
            status, body = self.post({"source": "txcx", "char": char})
            self.assertEqual((status, body["record"]["char"]), (200, char))
        waits = [call.args[0] for call in self.sleep.call_args_list if call.args[0]]
        self.assertEqual(len(waits), 1, waits)  # none before the first request
        self.assertTrue(6 < waits[0] <= 8, waits)

    def test_reports_a_character_the_site_lacks_and_errors(self):
        self.site.side_effect = not_found
        self.assertEqual(self.post({"source": "txcx", "char": "朗"})[0], 404)
        self.site.side_effect = lambda *_, **__: "verify you are human"
        status, body = self.post({"source": "txcx", "char": "明"})
        self.assertEqual(status, 502)
        self.assertIn("does not parse", body["error"])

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
