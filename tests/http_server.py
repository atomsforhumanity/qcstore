"""A static file server for the tests: GET with Range, HEAD, 404 and 416."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse


@contextmanager
def serve(root: Path, *, ranges: bool = True) -> Iterator[tuple[str, list[str]]]:
    """Serve ``root``; yield its URL and the list of request paths, as they arrive."""
    requests: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def _file(self) -> Path | None:
            path = unquote(urlparse(self.path).path).lstrip("/")
            target = (root / path).resolve()
            if root.resolve() not in target.parents or not target.is_file():
                return None
            return target

        def do_HEAD(self) -> None:  # noqa: N802
            target = self._file()
            self.send_response(200 if target else 404)
            self.send_header(
                "Content-Length", str(target.stat().st_size if target else 0)
            )
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            requests.append(self.path)
            target = self._file()
            if target is None:
                self.send_error(404)
                return
            data = target.read_bytes()
            header = self.headers.get("Range")
            if ranges and header:
                start = int(header.removeprefix("bytes=").split("-")[0])
                if start >= len(data):
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{len(data)}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header(
                    "Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}"
                )
                data = data[start:]
            else:
                self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/", requests
    finally:
        server.shutdown()
        server.server_close()
