#!/usr/bin/env python3
"""Serve the web app on this computer and let it download single characters.

serve.py [--port 8000] [fetch.py options such as --delay 10], then open http://localhost:8000
serve.py --allow-origin https://NAME.github.io    also downloads for a hosted copy of the app
"""
import argparse
import json
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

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


def origin_of(url):
    """What a browser calls a page's origin: "https://Name.github.io/app/" loses case and path."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise argparse.ArgumentTypeError(f"not a web address: {url}")
    return f"{parts.scheme}://{parts.netloc.lower()}"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, download, origins, **kwargs):
        self.download, self.origins = download, origins
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def reply(self, status, **body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.allow_origin()
        self.end_headers()
        self.wfile.write(data)

    def allow_origin(self):
        """Lets an allowed hosted page read the reply."""
        if (origin := self.headers.get("Origin")) in self.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def from_allowed_page(self):
        """The app, served here or from an allowed origin; no rebound host name."""
        port, host = self.server.server_port, self.headers.get("Host", "")
        return (host in (f"localhost:{port}", f"127.0.0.1:{port}")
                and self.headers.get("Origin") in (None, f"http://{host}", *self.origins))

    def do_GET(self):
        if self.path != "/api/sources":
            super().do_GET()
            return
        if not self.from_allowed_page():
            origin = self.headers.get("Origin")
            self.log_error("refused %s; to allow it: --allow-origin %s", origin, origin)
        self.reply(200, sources=list(fetch.FETCHERS))

    def do_OPTIONS(self):  # the browser asks this before a cross-origin POST
        if self.path != "/api/fetch" or not self.from_allowed_page():
            self.send_error(403)
            return
        self.send_response(204)
        self.allow_origin()
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if (self.path != "/api/fetch" or not self.from_allowed_page()
                or self.headers.get_content_type() != "application/json"):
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


def make_server(port, fetch_options, origins=()):
    args = fetch.parse_args(["--common", *fetch_options])  # --common: just "no items"
    handler = partial(Handler, download=Downloader(args), origins=tuple(origins))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--allow-origin", action="append", default=[], type=origin_of,
                        metavar="URL", help="hosted copy of the app that may download too")
    options, fetch_options = parser.parse_known_args()
    with make_server(options.port, fetch_options, options.allow_origin) as server:
        print(f"open http://localhost:{server.server_port}  (Ctrl-C stops)", flush=True)
        for origin in options.allow_origin:
            print(f"also downloads for {origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
