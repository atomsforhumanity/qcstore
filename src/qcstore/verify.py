"""Check a store's files: records complete and consistent, blobs intact, pointers right."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from .http import INDEX, LISTING, MANIFEST
from .store import (
    _RUN,
    Store,
    _key_dir,
    _pointer,
    _run_dir,
)

__all__ = ["Report", "verify"]


@dataclass
class Report:
    """What `verify` found.

    Attributes:
        keys: Calculations checked.
        runs: Complete runs checked.
        incomplete: Runs without ``record.json``: being written, or their writer died.
            Readers ignore them; they are not problems.
        problems: Everything wrong, one message each.
        repaired: Pointers rewritten (with ``repair``).
    """

    keys: int = 0
    runs: int = 0
    incomplete: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    repaired: list[str] = field(default_factory=list)


def verify(store: Store, *, repair: bool = False) -> Report:
    """Check every run of every calculation in a store.

    For each complete run: its record names its key and run, its output loads (every
    blob and array file matching its sha256), the key recomputed from its input is the
    key it is filed under, its output names its identities, and each of its carries'
    files matches its sha256. For each
    key: ``current.json`` names the runs the rules prefer.

    For an export (a store with ``manifest.json``, on disk or over HTTP), also: every
    directory's ``.listing`` names exactly its files and subdirectories, with their
    sizes and sha256; the root ``.listing``'s sha256 is the manifest's root digest; the
    index matches its sha256; and the manifest's counts of keys and runs are right.

    Args:
        store: The store.
        repair: Rewrite each ``current.json`` that is missing or wrong (a writer died
            between storing a run and updating the pointer). Nothing else is changed.

    Returns:
        The report.
    """
    if repair:
        store._writable()
    report = Report()
    strays: list[str] = []
    for key in store._keys(strays):
        report.keys += 1
        directory = _key_dir(key)
        for name in store.backend.list(directory):
            if _RUN.fullmatch(name) and not store.backend.exists(
                f"{directory}/{name}/record.json"
            ):
                report.incomplete.append(f"{directory}/{name}")
        try:
            runs = store._read_runs(key)
        except Exception as e:
            report.problems.append(f"{directory}: unreadable: {e}")
            continue
        for run in runs:
            report.runs += 1
            where = _run_dir(key, run.id)
            try:
                if (run.record["key"], run.record["run"]) != (key, run.id):
                    raise ValueError(
                        f"the record names {run.record['key']} {run.record['run']}"
                    )
                output = store._load(key, run.id, blobs=True)
                if store.key(output.input_data) != key:
                    raise ValueError("its input's key is not the key it is filed under")
                if not output.execution.identities:
                    raise ValueError("its output has no identities")
            except Exception as e:
                report.problems.append(f"{where}: {e}")
        if not runs:
            continue
        stored = store._pointer_now(key)
        if stored != _pointer(runs):
            if repair:
                store._update_pointer(key)
                report.repaired.append(f"{directory}/current.json")
            else:
                state = "missing" if stored is None else "stale"
                report.problems.append(
                    f"{directory}/current.json: {state}; `verify --repair` rewrites it"
                )
    report.problems += [
        f"{path}: not part of the layout (records/k1/<2 hex>/<64 hex>)"
        for path in strays
    ]
    _check_export(store, report)
    return report


def _check_export(store: Store, report: Report) -> None:
    """For an export: the listings, the root digest, the index, the counts."""
    backend = store.backend
    try:
        manifest: dict[str, Any] = json.loads(backend.get(MANIFEST))
    except FileNotFoundError:
        return
    root = _check_listing(store, "", report)
    if root is not None and root != manifest.get("root"):
        report.problems.append(
            f"{LISTING}: its sha256 {root} is not the manifest's root {manifest.get('root')}"
        )
    entry = manifest.get("index")
    if entry:
        try:
            data = backend.get(INDEX)
        except (FileNotFoundError, ValueError) as e:
            report.problems.append(f"{INDEX}: {e}")
        else:
            if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
                report.problems.append(f"{INDEX}: does not match the manifest's sha256")
    counts = manifest.get("counts") or {}
    for name, found in (("keys", report.keys), ("runs", report.runs)):
        if counts.get(name) != found:
            report.problems.append(
                f"{MANIFEST}: counts {counts.get(name)} {name}; the export holds {found}"
            )


def _check_listing(store: Store, directory: str, report: Report) -> str | None:
    """Check one directory's listing and everything under it; return its sha256."""
    backend = store.backend
    path = f"{directory}/{LISTING}" if directory else LISTING
    try:
        data = backend.get(path)
        entries = json.loads(data)["entries"]
    except FileNotFoundError:
        report.problems.append(f"{path}: missing")
        return None
    except (ValueError, KeyError, TypeError) as e:
        report.problems.append(f"{path}: unreadable: {e}")
        return None
    listed = sorted(e["name"] for e in entries)
    present = [
        name
        for name in backend.list(directory)
        if directory or not (name == MANIFEST or name.startswith(INDEX))
    ]
    if listed != present:
        missing = sorted(set(listed) - set(present))
        extra = sorted(set(present) - set(listed))
        report.problems.append(
            f"{path}: does not match its directory (listed but missing: {missing}; "
            f"present but not listed: {extra})"
        )
    for entry in entries:
        where = f"{directory}/{entry['name']}" if directory else entry["name"]
        if entry.get("type") == "dir":
            if _check_listing(store, where, report) != entry.get("sha256"):
                report.problems.append(
                    f"{where}/{LISTING}: not the sha256 listed for it"
                )
            continue
        try:
            content = backend.get(where)
        except (FileNotFoundError, ValueError) as e:
            report.problems.append(f"{where}: {e}")
            continue
        if len(content) != entry.get("size") or (
            hashlib.sha256(content).hexdigest() != entry.get("sha256")
        ):
            report.problems.append(f"{where}: does not match its listing")
    return hashlib.sha256(data).hexdigest()
