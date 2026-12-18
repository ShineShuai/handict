import functools
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import opendata


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class DownloadTest(unittest.TestCase):
    def test_progress_counts_all_missing_files_and_skips_cached_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "site").mkdir()
            (root / "site" / "a.bin").write_bytes(b"a" * 300_000)
            (root / "site" / "b.bin").write_bytes(b"b" * 10)
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), functools.partial(Quiet, directory=str(root / "site")))
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}/"
            sources = {"a.bin": url + "a.bin", "b.bin": url + "b.bin", "c.bin": url + "b.bin"}
            (root / "cache" / "open").mkdir(parents=True)
            (root / "cache" / "open" / "c.bin").write_bytes(b"cached")
            seen = []
            with mock.patch.object(opendata, "SOURCES", sources), \
                    mock.patch.object(opendata, "CACHE", root / "cache"):
                self.assertEqual(opendata.missing(), ["a.bin", "b.bin"])
                opendata.download_all(seen.append)
                self.assertEqual(opendata.missing(), [])
                opendata.download_all(seen.append)  # nothing left to do
            self.assertEqual(seen, sorted(seen))
            self.assertEqual((seen[0], seen[-1]), (0.0, 1.0))
            self.assertIn(0.5, seen)  # first file done, second not started


if __name__ == "__main__":
    unittest.main()
