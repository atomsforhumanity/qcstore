"""Frozen exports: a selection of a store, written once, to publish or archive.

`export` copies the chosen runs of the chosen calculations into a new directory that
never changes afterwards. The directory is an ordinary store, read-only, plus:

- a ``.listing`` file in every directory: its files' names, sizes and sha256, and the
  sha256 of each subdirectory's ``.listing``, so a static file server (which cannot list
  directories) can serve it to `HttpBackend`, and one root digest pins every byte;
- ``manifest.json`` at the root: what was selected and how, what was redacted, the
  counts, and the root digest (the sha256 of the root ``.listing``);
- ``index.sqlite``, complete, so readers need not build one.

``manifest.json`` and ``index.sqlite`` sit outside the root digest: they hold a creation
time and SQLite's own bytes. Everything else is deterministic: the same source,
selection and options give byte-identical files.

Redaction (on by default) keeps measured numbers with their hardware and removes what
names machines and people: see `export`.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .http import INDEX, LISTING, MANIFEST
from .store import (
    FORMAT,
    Store,
    _canonical,
    _check_key,
    _check_strings,
    _check_tags,
    _digest,
    _dumps,
    _key_dir,
    _pointer,
    _preferred,
    _run_dir,
    _RunFiles,
)

__all__ = ["EXPORT_FORMAT", "export"]

#: The version of the export layout (listings and manifest), in ``manifest.json``.
EXPORT_FORMAT = 1
#: The export's journal: one change per key, in key order, with no times.
JOURNAL = "journals/export/journal.jsonl"
#: A scrub pattern's label: what the manifest shows instead of the pattern.
_LABEL = re.compile(r"[a-z0-9_-]([a-z0-9._-]{0,62}[a-z0-9_-])?")
#: The keys an export was asked for, when it was given keys.
KEYS = "keys.txt"


def export(
    store: Store,
    dest: str | Path,
    *,
    tags: Iterable[str] = (),
    query: Mapping[str, Any] | None = None,
    keys: Iterable[str] | None = None,
    identities: Mapping[str, str] | None = None,
    all_runs: bool = False,
    include_withdrawn: bool = False,
    all_tags: bool = False,
    redact: bool = True,
    keep_extras: Iterable[str] = (),
    keep_meta: Iterable[str] = (),
    drop_blobs: Iterable[str] = (),
    scrub: Mapping[str, str] | None = None,
    source_id: str | None = None,
    dry_run: bool = False,
    check: bool = True,
) -> dict[str, Any]:
    """Write a frozen export of a selection of a store.

    The selection picks calculations (keys); the run policy picks their runs. By default
    each key's preferred run (the latest success not withdrawn, else the latest run not
    withdrawn) is exported; a key whose runs are all withdrawn is left out.

    Redaction rewrites records and text blobs, never inputs, so keys stay the same:

    - in every ``execution``, at any depth: ``scratch_dir`` is dropped, ``hostname``
      becomes a stable pseudonym (``host-1``, ``host-2``, ... in order of first
      appearance), and ``extras`` is emptied except for ``keep_extras``; the hardware
      and the measured numbers (``host_cpu``, ``host_mem_gib``, ``cpu_model``,
      ``devices``, ``threads``, ``timings``, peak memory) stay;
    - run ``meta`` is emptied except for ``keep_meta``;
    - each hostname and scratch directory found is replaced (by its pseudonym, by
      ``<scratch>``) in every string of a record outside ``input_data``, and in every
      text blob that is not an input file;
    - withdrawal and carry authors become ``user-1``, ``user-2``, ...; a carry
      rewritten gets a new id.

    Args:
        store: The source store.
        dest: A new directory, or an empty one.
        tags: Select the calculations with any of these tags.
        query: Select the calculations with a run matching `Index.query` with these
            arguments (``{"program": "xtb", "success": true}``).
        keys: Select these calculations; they are written to ``keys.txt``.
        identities: Export runs valid for these identities only (produced by them or
            carried to them): one code version per dataset.
        all_runs: Export every run of each key, not only the preferred one.
        include_withdrawn: With ``all_runs``, keep withdrawn runs and their markers.
        all_tags: Keep every tag of each key; by default only the selected ``tags``.
        redact: Redact as above.
        keep_extras: ``execution.extras`` entries to keep when redacting.
        keep_meta: Run ``meta`` entries to keep when redacting.
        drop_blobs: Leave out logs and files whose path in the output matches one of
            these globs (``logs``, ``*.logs``, ``results.files.*``). Input files and
            arrays are never left out.
        scrub: Regular expressions (Python's ``re``) by label, to replace by
            ``<scrubbed>`` in every string of a record outside ``input_data``, in
            withdrawal reasons and carry evidence, and in every text blob that is not an
            input file: for what a program records that redaction does not know of
            (``{"build-paths": "/opt/builds/[^ ]*"}``). Applied with or without
            ``redact``. The manifest records each label and how many matches it
            replaced, never the pattern, which may itself name what it hides.
        source_id: An opaque name for the source, recorded in the manifest; never a
            path.
        dry_run: Write nothing; return the manifest the export would have, without
            its digests.
        check: Run `verify` on the export and raise if it finds a problem.

    Returns:
        The manifest, as written to ``manifest.json``.

    Raises:
        ValueError: More than one selection, an invalid key or tag, ``dest`` not empty,
            or (with ``check``) a problem in the written export.
    """
    if include_withdrawn and not all_runs:
        raise ValueError("include_withdrawn keeps withdrawn runs with all_runs only.")
    selection, selected = _select(store, tags=tags, query=query, keys=keys)
    wanted = (
        None if identities is None else dict(sorted(_check_strings(identities).items()))
    )
    policy = _Policy(wanted, all_runs, include_withdrawn)
    kept_tags = None if all_tags else set(_check_tags(tags))
    drop = list(drop_blobs)
    dest = Path(dest)
    if not dry_run:
        if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
            raise ValueError(f"{dest} is not empty: an export goes to a new directory.")

    # Pass 1: the runs, and every name redaction replaces, in a fixed order.
    plan: list[tuple[str, list[str]]] = []
    redactor = _Redactor(redact, keep_extras, keep_meta, scrub)
    for key in selected:
        chosen = policy.choose(store._read_runs(key))
        if chosen:
            plan.append((key, [r.id for r in chosen]))
            for run in chosen:
                redactor.observe(run)
    redactor.seal()

    # Pass 2: write each key's files.
    out = _Writer(None if dry_run else dest)
    counts = _Counts()
    journal: list[bytes] = []
    for n, (key, run_ids) in enumerate(plan, start=1):
        runs = [r for r in store._read_runs(key) if r.id in run_ids]
        written = [
            _write_run(store, out, key, run, redactor, drop, counts) for run in runs
        ]
        names = store.backend.list(f"{_key_dir(key)}/tags")
        for tag in names if kept_tags is None else sorted(kept_tags & set(names)):
            out.put(f"{_key_dir(key)}/tags/{tag}", b"")
        out.put(f"{_key_dir(key)}/current.json", _dumps(_pointer(written)))
        journal.append(_line({"n": n, "op": "export", "key": key, "runs": run_ids}))
        journal.append(_line({"done": n}))
        counts.keys += 1

    manifest: dict[str, Any] = {
        "format": EXPORT_FORMAT,
        "record_format": FORMAT,
        "qcstore": _version(),
        "created": datetime.now(UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "root": None,
        "index": None,
        "source_id": source_id,
        "selection": selection,
        "runs": {
            "policy": "all" if all_runs else "preferred",
            "identities": wanted,
            "include_withdrawn": include_withdrawn,
        },
        "tags": "all" if all_tags else "selected",
        "redaction": redactor.describe(),
        "dropped_blobs": drop,
        "counts": counts.describe(),
    }
    if dry_run:
        return manifest

    out.put(JOURNAL, b"".join(journal))
    if "keys" in selection:
        out.put(KEYS, _keys_file(selected))
    store_out = Store(dest)
    store_out.index()
    for leftover in dest.glob(f"{INDEX}-*"):  # SQLite's own, if any survived
        leftover.unlink()
    index = dest / INDEX
    manifest["index"] = {"sha256": _file_digest(index), "size": index.stat().st_size}
    manifest["root"] = _write_listings(dest)
    (dest / MANIFEST).write_bytes(_dumps(manifest))
    if check:
        from .verify import verify

        report = verify(Store(dest))
        if report.problems:
            raise ValueError(
                f"The export in {dest} has problems:\n" + "\n".join(report.problems)
            )
    return manifest


# ---------------------------------------------------------------------- selection


def _select(
    store: Store,
    *,
    tags: Iterable[str],
    query: Mapping[str, Any] | None,
    keys: Iterable[str] | None,
) -> tuple[dict[str, Any], list[str]]:
    """The selection as given (for the manifest), and its keys in order."""
    tags = _check_tags(tags)
    given = [name for name, value in (("tags", tags), ("query", query), ("keys", keys))
             if value]  # fmt: skip
    if len(given) > 1:
        raise ValueError(f"Select by one of tags, query or keys; got {given}.")
    if tags:
        marks = ", ".join("?" * len(tags))
        rows = store.index().sql(
            f"SELECT DISTINCT key FROM tags WHERE tag IN ({marks})", tags
        )
        return {"tags": tags}, sorted(row["key"] for row in rows)
    if query:
        document = json.loads(json.dumps(dict(query)))  # JSON, as it will be recorded
        rows = store.index().query(**document)
        return {"query": document}, sorted({row["key"] for row in rows})
    if keys is not None:
        chosen = sorted({_check_key(k) for k in keys})
        return {
            "keys": {
                "file": KEYS,
                "sha256": _digest(_keys_file(chosen)),
                "count": len(chosen),
            }
        }, chosen
    return {"all": True}, list(store.iter())


def _keys_file(keys: list[str]) -> bytes:
    return "".join(f"{key}\n" for key in keys).encode()


@dataclass
class _Policy:
    """Which runs of a key are exported."""

    identities: dict[str, str] | None
    all_runs: bool
    include_withdrawn: bool

    def choose(self, runs: list[_RunFiles]) -> list[_RunFiles]:
        if self.identities is not None:
            runs = [r for r in runs if self.identities in r.valid_for]
        if not self.all_runs:
            preferred = _preferred(runs)
            return [r for r in runs if r.id == preferred]
        if self.include_withdrawn:
            return runs
        return [r for r in runs if r.withdrawn is None]


# ---------------------------------------------------------------------- redaction


class _Redactor:
    """Names of machines and people, collected once, replaced everywhere."""

    def __init__(
        self,
        enabled: bool,
        keep_extras: Iterable[str],
        keep_meta: Iterable[str],
        scrub: Mapping[str, str] | None = None,
    ) -> None:
        self.enabled = enabled
        self.scrub: list[tuple[str, re.Pattern[str]]] = []
        for label, pattern in (scrub or {}).items():
            if not isinstance(label, str) or not _LABEL.fullmatch(label):
                raise ValueError(
                    f"A scrub label is 1-64 of a-z, 0-9, '.', '_' and '-'; got {label!r}."
                )
            try:
                self.scrub.append((label, re.compile(pattern)))
            except (re.error, TypeError) as e:
                raise ValueError(
                    f"Scrub {label!r} is not a regular expression: {e}"
                ) from None
        self.scrubbed = {label: 0 for label, _ in self.scrub}
        self.keep_extras = sorted(set(keep_extras))
        self.keep_meta = sorted(set(keep_meta))
        self.hosts: dict[str, str] = {}
        self.users: dict[str, str] = {}
        self.scratch: set[str] = set()
        self._pattern: re.Pattern[str] | None = None

    def observe(self, run: _RunFiles) -> None:
        """Note the names in a run, so pseudonyms follow first appearance."""
        if not self.enabled:
            return
        for execution in _executions(run.record["output"]):
            host = execution.get("hostname")
            if isinstance(host, str) and host:
                _pseudonym(self.hosts, "host", host)
            scratch = execution.get("scratch_dir")
            if isinstance(scratch, str) and scratch:
                self.scratch.add(scratch)
        authors = [c.get("by") for c in run.carries]
        if run.withdrawn is not None:
            authors.insert(0, run.withdrawn.get("by"))
        for by in authors:
            if isinstance(by, str):
                _pseudonym(self.users, "user", by)

    def seal(self) -> None:
        """Build the replacement pattern: longest names first."""
        names = sorted(
            [*self.hosts, *self.scratch], key=lambda name: (-len(name), name)
        )
        if names:
            alternatives = "|".join(re.escape(name) for name in names)
            self._pattern = re.compile(
                rf"(?<![A-Za-z0-9_-])(?:{alternatives})(?![A-Za-z0-9_-])"
            )

    @property
    def active(self) -> bool:
        """Whether strings are rewritten: redaction, or patterns to scrub."""
        return self.enabled or bool(self.scrub)

    def text(self, value: str) -> str:
        """A string with every host and scratch directory replaced, then scrubbed."""
        if self._pattern is not None:
            value = self._pattern.sub(
                lambda m: self.hosts.get(m.group(), "<scratch>"), value
            )
        for label, pattern in self.scrub:
            value, n = pattern.subn("<scrubbed>", value)
            self.scrubbed[label] += n
        return value

    def record(self, record: dict[str, Any]) -> None:
        """Redact a record in place: executions, meta, then every string."""
        if not self.active:
            return
        if self.enabled:
            self._metadata(record)
        record["meta"] = self._strings(record["meta"])
        record["output"] = self._strings(record["output"])

    def _metadata(self, record: dict[str, Any]) -> None:
        record["meta"] = {
            k: v for k, v in record["meta"].items() if k in self.keep_meta
        }
        for execution in _executions(record["output"]):
            execution.pop("scratch_dir", None)
            host = execution.get("hostname")
            if isinstance(host, str) and host:
                execution["hostname"] = _pseudonym(self.hosts, "host", host)
            extras = execution.get("extras") or {}
            execution["extras"] = {
                k: v for k, v in extras.items() if k in self.keep_extras
            }

    def marker(self, document: dict[str, Any]) -> dict[str, Any]:
        """A withdrawal or carry document with its author and text redacted."""
        if not self.active:
            return document
        out = dict(document)
        if self.enabled and isinstance(out.get("by"), str):
            out["by"] = _pseudonym(self.users, "user", out["by"])
        for name in ("reason", "evidence"):
            if name in out:
                out[name] = self._strings(out[name])
        return out

    def describe(self) -> dict[str, Any]:
        """The redactions, for the manifest."""
        if not self.enabled:
            return {"enabled": False, "scrub": self._scrub_counts()}
        return {
            "enabled": True,
            "scrub": self._scrub_counts(),
            "hostname": "pseudonyms",
            "hosts": len(self.hosts),
            "scratch_dir": "dropped",
            "extras_kept": self.keep_extras,
            "meta_kept": self.keep_meta,
            "authors": "pseudonyms",
            "text": (
                "hostnames and scratch directories replaced, and the scrub patterns "
                "replaced by <scrubbed>, outside input_data"
            ),
        }

    def _scrub_counts(self) -> list[dict[str, Any]]:
        return [{"label": k, "matches": n} for k, n in self.scrubbed.items()]

    def _strings(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self._strings(item) for item in value]
        if isinstance(value, dict):
            return {
                name: item if name == "input_data" else self._strings(item)
                for name, item in value.items()
            }
        return value


def _pseudonym(table: dict[str, str], prefix: str, name: str) -> str:
    """A name's pseudonym, numbered in order of first appearance."""
    if name not in table:
        table[name] = f"{prefix}-{len(table) + 1}"
    return table[name]


def _executions(document: Any) -> Iterator[dict[str, Any]]:
    """Every ``execution`` object in a saved output, at any depth, in document order."""
    if isinstance(document, dict):
        for name, value in document.items():
            if name == "input_data":
                continue
            if name == "execution" and isinstance(value, dict):
                yield value
            yield from _executions(value)
    elif isinstance(document, list):
        for item in document:
            yield from _executions(item)


# ---------------------------------------------------------------------- writing


class _Writer:
    """Files to a directory, or nowhere (a dry run)."""

    def __init__(self, root: Path | None) -> None:
        self.root = root
        self.carries: set[str] = set()  # shared by runs: written once

    def put(self, path: str, data: bytes) -> None:
        if self.root is None:
            return
        if path.startswith("carries/"):
            if path in self.carries:
                return
            self.carries.add(path)
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


@dataclass
class _Counts:
    keys: int = 0
    runs: int = 0
    blobs: int = 0
    bytes: int = 0
    by_identities: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_model: dict[str, dict[str, Any]] = field(default_factory=dict)

    def add(self, key: str, record: dict[str, Any], sizes: list[int]) -> None:
        self.runs += 1
        self.blobs += len(sizes) - 1
        self.bytes += sum(sizes)
        output = record["output"]
        inp = output["input_data"]
        model = inp.get("model") or {}
        identities = (output.get("execution") or {}).get("identities") or {}
        groups = (
            (self.by_identities, {"identities": identities}),
            (
                self.by_model,
                {
                    "program": inp.get("program"),
                    "calctype": inp.get("calctype"),
                    "method": model.get("method"),
                    "basis": model.get("basis"),
                },
            ),
        )
        for table, fields in groups:
            entry = table.setdefault(
                _canonical(fields), {**fields, "keys": set(), "runs": 0}
            )
            entry["keys"].add(key)
            entry["runs"] += 1

    def describe(self) -> dict[str, Any]:
        def rows(table: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                {**entry, "keys": len(entry["keys"])}
                for _, entry in sorted(table.items())
            ]

        return {
            "keys": self.keys,
            "runs": self.runs,
            "blobs": self.blobs,
            "bytes": self.bytes,
            "by_identities": rows(self.by_identities),
            "by_model": rows(self.by_model),
        }


def _write_run(
    store: Store,
    out: _Writer,
    key: str,
    run: _RunFiles,
    redactor: _Redactor,
    drop: list[str],
    counts: _Counts,
) -> _RunFiles:
    """Write one run (redacted, blobs dropped); return it as the export holds it."""
    directory = _run_dir(key, run.id)
    record = run.record
    blobs: dict[str, bytes] = {}
    for name, entry in list(record["blobs"].items()):
        path = _readable(name)
        protected = path.startswith("input_data.") or name.endswith(".npy")
        if not protected and any(fnmatch.fnmatchcase(path, p) for p in drop):
            del record["blobs"][name]
            continue
        data = store.backend.get(f"{directory}/blobs/{name}")
        if redactor.active and not protected and not entry.get("binary"):
            data = redactor.text(data.decode("utf-8")).encode("utf-8")
            entry["sha256"] = _digest(data)
        blobs[name] = data
    redactor.record(record)
    document = _dumps(record)
    for name, data in blobs.items():
        out.put(f"{directory}/blobs/{name}", data)
    out.put(f"{directory}/record.json", document)
    counts.add(key, record, [len(document), *map(len, blobs.values())])

    withdrawn = None
    if run.withdrawn is not None:
        withdrawn = redactor.marker(run.withdrawn)
        out.put(f"{directory}/withdrawn.json", _dumps(withdrawn))
    carries = []
    for carry in run.carries:
        body = redactor.marker({k: v for k, v in carry.items() if k != "id"})
        text = _dumps(body)
        carry_id = _digest(text)
        out.put(f"carries/{carry_id}.json", text)
        out.put(f"{directory}/carries/{carry_id}", b"")
        carries.append({"id": carry_id, **body})
    return _RunFiles(run.id, record, withdrawn, carries)


def _readable(name: str) -> str:
    """A blob's path in the output (``results.files.a.txt``) from its file name."""
    parts = [unquote(part) for part in name.split(".")]
    return ".".join(parts[1:] if parts[0] == "output" else parts)


def _line(event: Mapping[str, Any]) -> bytes:
    return (json.dumps(event, separators=(",", ":")) + "\n").encode()


def _write_listings(root: Path) -> str:
    """Write a ``.listing`` in every directory, deepest first; return the root digest."""

    def listing(directory: Path, top: bool) -> bytes:
        entries: list[dict[str, Any]] = []
        for child in sorted(directory.iterdir(), key=lambda p: p.name):
            name = child.name
            if name.startswith(".") or (
                top and (name == MANIFEST or name.startswith(INDEX))
            ):
                continue
            if child.is_dir():
                sub = listing(child, top=False)
                entries.append({"name": name, "type": "dir", "sha256": _digest(sub)})
            else:
                entries.append(
                    {
                        "name": name,
                        "type": "file",
                        "size": child.stat().st_size,
                        "sha256": _file_digest(child),
                    }
                )
        document = _listing_bytes(entries)
        (directory / LISTING).write_bytes(document)
        return document

    return _digest(listing(root, top=True))


def _listing_bytes(entries: list[dict[str, Any]]) -> bytes:
    """A listing: one entry per line, sorted by name, so it diffs and greps well."""
    lines = ",\n".join("  " + json.dumps(e, separators=(", ", ": ")) for e in entries)
    body = f"\n{lines}\n" if entries else ""
    return f'{{"format": {EXPORT_FORMAT}, "entries": [{body}]}}\n'.encode()


def _file_digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _version() -> str:
    from importlib.metadata import version

    return version("qcstore")
