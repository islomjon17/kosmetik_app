"""Lokal statik server: frontend/dist ni beradi va /scans/<uuid>/ ni scan.html ga yo‘naltiradi."""
import http.server
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "dist"
PORT = int(os.environ.get("PORT", "8090"))
SCAN_RE = re.compile(r"^/scans/[0-9a-fA-F-]{36}/?$")


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if SCAN_RE.match(path):
            self.path = "/scan.html"
        return super().do_GET()


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
