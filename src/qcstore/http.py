"""Reading a published store over HTTP: a frozen export, opened from its URL.

`qcstore export` writes a store that never changes, with a ``.listing`` file in every
directory (HTTP has no directory listing) and a ``manifest.json`` at its root naming the
root digest. `HttpBackend` reads such a store from any static file server:

```python
store = Store("https://datasets.example.org/water/v2/store/")
store.get(key)
store.index().query(tag="screen")
```

Every file is checked against the sha256 its directory's ``.listing`` gives, and is
cached under ``~/.cache/qcstore/`` by the export's root digest, so a file is fetched
once. ``QCSTORE_CACHE=0`` turns the cache off; ``QCSTORE_CACHE=<directory>`` moves it.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
from collections import OrderedDict
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

__all__ = ["HttpBackend", "LISTING", "MANIFEST"]

#: The file in every directory of an export that lists the directory.
LISTING = ".listing"
#: The export's description, at its root: outside the root digest.
MANIFEST = "manifest.json"
#: The export's SQLite index, at its root: outside the root digest.
INDEX = "index.sqlite"

_LISTINGS_KEPT = 4096


class HttpBackend:
    """A frozen export served over HTTP or HTTPS, read-only.

    ``list`` reads a directory's ``.listing``; ``exists`` looks a name up in its parent's
    listing (so directories, which object stores cannot answer HEAD for, exist too);
    ``get`` fetches a file and checks it against its listing. Writes raise
    `PermissionError`.

    Attributes:
        url: The store's root URL, ending in ``/``.
        read_only: Always True.
    """

    read_only = True

    def __init__(
        self,
        url: str,
        *,
        cache: str | os.PathLike[str] | None | bool = True,
        timeout: float = 60.0,
        retries: int = 3,
    ) -> None:
        """Open the export at ``url``; nothing is fetched until it is read.

        Args:
            url: The store's root: the directory holding ``manifest.json``.
            cache: True for the default cache directory (``QCSTORE_CACHE``, else
                ``~/.cache/qcstore``; ``QCSTORE_CACHE=0`` turns it off), a directory,
                or False/None for no cache on disk.
            timeout: Seconds to wait for each request.
            retries: Attempts per request on network errors and server errors (5xx).
        """
        self.url = url if url.endswith("/") else url + "/"
        self.timeout = timeout
        self.retries = max(1, retries)
        self._cache_root = _cache_root(cache)
        self._manifest: dict[str, Any] | None = None
        self._listings: OrderedDict[str, dict[str, dict[str, Any]]] = OrderedDict()
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        """Show the URL."""
        return f"HttpBackend({self.url!r})"

    # ------------------------------------------------------------------ the export

    @property
    def manifest(self) -> dict[str, Any]:
        """The export's ``manifest.json``, fetched once per backend."""
        if self._manifest is None:
            data = self._fetch(MANIFEST)
            if data is None:
                raise FileNotFoundError(
                    f"{self.url}{MANIFEST} not found: this URL is not a qcstore export. "
                    "Only stores written by `qcstore export` can be read over HTTP."
                )
            manifest = json.loads(data)
            if not isinstance(manifest, dict) or "root" not in manifest:
                raise ValueError(f"{self.url}{MANIFEST} is not a qcstore manifest.")
            self._manifest = manifest
        return self._manifest

    @property
    def cache_dir(self) -> Path | None:
        """This export's directory in the cache, by its root digest; None without one."""
        if self._cache_root is None:
            return None
        return self._cache_root / "exports" / str(self.manifest["root"])

    def local_index(self) -> Path:
        """A local copy of the export's ``index.sqlite``, downloaded once and checked.

        Returns:
            The file's path: in the cache, or in a temporary directory without one. It
            does not exist if the export ships no index; `Store.index` then builds it.
        """
        directory = self.cache_dir
        if directory is None:
            directory = Path(tempfile.mkdtemp(prefix="qcstore-index-"))
        path = directory / INDEX
        entry = self.manifest.get("index")
        if path.exists() or not entry:
            return path
        data = self._fetch(INDEX)
        if data is None:
            raise FileNotFoundError(
                f"{self.url}{INDEX}: named in the manifest, missing."
            )
        _check(f"{self.url}{INDEX}", data, entry)
        _write_atomic(path, data)
        return path

    # ------------------------------------------------------------------ Backend

    def get(self, path: str, start: int = 0) -> bytes:
        """Return a file's bytes from offset ``start``, checked against its listing.

        Raises:
            FileNotFoundError: No such file in the export.
            ValueError: The bytes do not match the listing's size or sha256.
        """
        _check_path(path)
        name = PurePosixPath(path).name
        if name == LISTING or path == MANIFEST:
            data = self._fetch(path)  # checked by whoever reads it: `verify`
            if data is None:
                raise FileNotFoundError(path)
            return data[start:]
        entry = self._entry(path)
        cached = self._cached(path)
        if cached is not None and cached.exists():
            with cached.open("rb") as f:
                f.seek(start)
                return f.read()
        if cached is None and start:
            data = self._fetch(path, start)
            if data is None:
                raise FileNotFoundError(path)
            return data
        data = self._fetch(path)
        if data is None:
            raise FileNotFoundError(f"{self.url}{path}: listed, but not served.")
        _check(f"{self.url}{path}", data, entry)
        if cached is not None:
            _write_atomic(cached, data)
        return data[start:]

    def put(self, path: str, data: bytes, *, replace: bool = False) -> None:
        """Refuse: an export is read-only."""
        raise self._read_only()

    def append(self, path: str, data: bytes) -> None:
        """Refuse: an export is read-only."""
        raise self._read_only()

    def delete(self, path: str) -> None:
        """Refuse: an export is read-only."""
        raise self._read_only()

    def exists(self, path: str) -> bool:
        """Whether a file or directory is in the export: its parent's listing says."""
        _check_path(path)
        parent, _, name = path.rpartition("/")
        return name in self._listing(parent)

    def list(self, path: str) -> list[str]:
        """The names directly inside a directory, sorted; empty if it does not exist."""
        return sorted(self._listing(path.strip("/")))

    # ------------------------------------------------------------------ internals

    def _read_only(self) -> PermissionError:
        return PermissionError(
            f"{self.url} is a published export, read-only. Copy what you need into a "
            "store of your own: Store(url).copy_to(Store(path), keys)."
        )

    def _entry(self, path: str) -> dict[str, Any]:
        """A file's entry in its directory's listing (the index's: in the manifest)."""
        if path == INDEX:
            entry = self.manifest.get("index")
            if not entry:
                raise FileNotFoundError(f"{self.url} ships no {INDEX}.")
            return entry  # type: ignore[no-any-return]
        parent, _, name = path.rpartition("/")
        entry = self._listing(parent).get(name)
        if entry is None or entry.get("type") != "file":
            raise FileNotFoundError(f"{self.url}{path}: not in the export.")
        return entry

    def _listing(self, directory: str) -> dict[str, dict[str, Any]]:
        """A directory's listing by name; empty if the directory does not exist.

        A directory that its parent's listing, already read, does not name is empty
        without a request: a run's absent ``carries`` costs nothing once the run's
        listing is in hand. A parent not yet read is not fetched for this, so a cold
        read of one key does not pull the large listings above it.
        """
        parent, _, name = directory.rpartition("/")
        with self._lock:
            if directory in self._listings:
                self._listings.move_to_end(directory)
                return self._listings[directory]
            known = self._listings.get(parent) if directory else None
        if known is not None:
            entry = known.get(name)
            if entry is None or entry.get("type") != "dir":
                return {}
        path = f"{directory}/{LISTING}" if directory else LISTING
        cached = self._cached(path)
        data = cached.read_bytes() if cached is not None and cached.exists() else None
        if data is None:
            data = self._fetch(path)
            if data is not None and cached is not None:
                _write_atomic(cached, data)
        entries = {}
        if data is not None:
            document = json.loads(data)
            entries = {entry["name"]: entry for entry in document["entries"]}
        with self._lock:
            self._listings[directory] = entries
            while len(self._listings) > _LISTINGS_KEPT:
                self._listings.popitem(last=False)
        return entries

    def _cached(self, path: str) -> Path | None:
        directory = self.cache_dir
        return None if directory is None else directory / "files" / path

    def _fetch(self, path: str, start: int = 0) -> bytes | None:
        """GET a file (from ``start``, by a Range request); None if it is not there."""
        request = Request(
            self.url + quote(path, safe="/"),
            headers={"User-Agent": "qcstore", "Accept-Encoding": "identity"},
        )
        if start:
            request.add_header("Range", f"bytes={start}-")
        for attempt in range(self.retries):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    data: bytes = response.read()
                    length = response.headers.get("Content-Length")
                    if length is not None and int(length) != len(data):
                        raise HTTPException(
                            f"short read: {len(data)} of {length} bytes"
                        )
                    if start and response.status == 200:  # the server ignored Range
                        data = data[start:]
                    return data
            except HTTPError as e:
                if e.code == 404:
                    return None
                if e.code == 416:  # nothing at or after ``start``
                    return b""
                if e.code < 500 or attempt == self.retries - 1:
                    raise OSError(f"GET {request.full_url}: HTTP {e.code}") from e
            except (URLError, HTTPException, TimeoutError, ConnectionError) as e:
                if attempt == self.retries - 1:
                    raise OSError(f"GET {request.full_url}: {e}") from e
            time.sleep(0.5 * 2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover


def _cache_root(cache: str | os.PathLike[str] | None | bool) -> Path | None:
    if cache is None or cache is False:
        return None
    if cache is True:
        setting = os.environ.get("QCSTORE_CACHE")
        if setting is not None and setting.strip() in ("", "0"):
            return None
        if setting:
            return Path(setting).expanduser()
        base = os.environ.get("XDG_CACHE_HOME") or "~/.cache"
        return Path(base).expanduser() / "qcstore"
    return Path(cache).expanduser()


def _check_path(path: str) -> None:
    parts = PurePosixPath(path).parts
    if parts and (parts[0] == "/" or ".." in parts):
        raise ValueError(f"A store path is relative and stays inside: {path!r}.")


def _check(where: str, data: bytes, entry: dict[str, Any]) -> None:
    """Refuse bytes that are not the file the listing describes."""
    size = entry.get("size")
    if size is not None and size != len(data):
        raise ValueError(f"{where}: {len(data)} bytes; its listing says {size}.")
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError(f"{where} does not match the sha256 in its listing.")


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
