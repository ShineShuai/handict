#!/usr/bin/env python3
"""Serve the web app on this computer and let it download single characters.

serve.py [--port 8000] [fetch.py options such as --delay 10], then open http://localhost:8000
"""
import argparse
import json
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import fetch
from parse import ROOT


class Downloader:
    """One character at a time, keeping fetch.py's pause between site requests."""

    def __init__(self, args):
        self.args, self.lock, self.next_request = args, threading.Lock(), 0.0

    def __call__(self, source, char):
        """The character's record, or None if the source has none."""
        with self.lock:
            online = source == "txcx" and not fetch.cached_page(char)
            if online:
                time.sleep(max(0.0, self.next_request - time.monotonic()))
            try:
                records = list(fetch.FETCHERS[source]([char], self.args))
                return records[0] if records else None
            finally:
                if online:
                    pause = fetch.random_delay(self.args.delay, self.args.max_delay)
                    self.next_request = time.monotonic() + pause


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, download, **kwargs):
        self.download = download
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def reply(self, status, **body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def from_this_page(self):
        """True for the app's own requests: no other web site, no rebound host name."""
        port, host = self.server.server_port, self.headers.get("Host", "")
        return (host in (f"localhost:{port}", f"127.0.0.1:{port}")
                and self.headers.get("Origin") in (None, f"http://{host}")
                and self.headers.get_content_type() == "application/json")

    def do_GET(self):
        if self.path == "/api/sources":
            self.reply(200, sources=list(fetch.FETCHERS))
        else:
            super().do_GET()

    def do_POST(self):
        if self.path != "/api/fetch" or not self.from_this_page():
            self.send_error(403)
            return
        try:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            source, char = request["source"], request["char"]
            if source not in fetch.FETCHERS or len(char) != 1 or not fetch.is_hanzi(char):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            self.reply(400, error="请求无效")
            return
        try:
            record = self.download(source, char)
        except (Exception, SystemExit) as error:  # SystemExit: fetch.py's "stopping" errors
            self.log_error("%s %s: %s", source, char, error)
            self.reply(502, error=str(error))
            return
        if record:
            self.reply(200, record=record)
        else:
            self.reply(404, error="这个来源没有这个字")


def make_server(port, fetch_options):
    args = fetch.parse_args(["--common", *fetch_options])  # --common: just "no items"
    handler = partial(Handler, download=Downloader(args))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    options, fetch_options = parser.parse_known_args()
    with make_server(options.port, fetch_options) as server:
        print(f"open http://localhost:{server.server_port}  (Ctrl-C stops)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
