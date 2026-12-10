# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [unreleased]

### Changed

- The docs are built with [afh-docs](https://github.com/atomsforhumanity/afh-docs), AFH's shared setup on Zensical, and are versioned: [qcstore.docs.afh.org](https://qcstore.docs.afh.org/) redirects to `latest/` (the newest release), each minor release has its own copy (`X.Y/`) and `next/` follows the `next` branch, with a version selector. Every site publishes `llms.txt`, `llms-full.txt` and a Markdown copy of each page for agents. Links to the old unversioned pages redirect to `latest/`.

## [0.2.0] - 2026-12-09

Publishing a store: frozen, redacted exports with a digest over every file, read back over HTTP.

### Added

- `qcstore export SRC DEST` (and `qcstore.export`) writes a frozen export of a selection of a store, to publish or archive. It selects by tag, by index query or by a keys file. By default it takes each key's preferred run; `--identities` restricts runs to one identity set, and `--all-runs` and `--include-withdrawn` widen the selection. It keeps only the selected tags, and carries come along with the runs they name.
- Exports are redacted by default. In every `execution`, host names become stable pseudonyms, the scratch dir is dropped, and `extras` is emptied; run `meta` is emptied, and withdrawal and carry authors become pseudonyms. Host names and scratch dirs are also replaced in text blobs and in strings outside the input. Hardware and measured numbers are kept, and keys don't change. `--drop-blobs GLOB` leaves out logs and files. `--scrub LABEL=REGEX` replaces what redaction doesn't know about (a program's build paths or registry addresses) with `<scrubbed>`, everywhere outside the input, with or without redaction. The manifest and `--dry-run` record each label and its match count, never the pattern.
- Every exported directory has a `.listing` with each file's size and sha256 and each subdirectory's listing sha256. The root listing's sha256 is the export's root digest, recorded in `manifest.json` together with the selection, the run policy, the redactions and the counts. Exports are deterministic and ship a complete `index.sqlite`. `--dry-run` prints the manifest it would write, as JSON.
- `Store("https://...")` reads a published export through `HttpBackend`, using the standard library only. Every file is checked against its listing and cached under `~/.cache/qcstore` (`QCSTORE_CACHE`), and `store.index()` downloads the shipped index once.
- `verify` checks an export's listings, root digest, index and counts, on disk or over HTTP.
- A `qcstore` command, the same as `python -m qcstore`.

### Changed

- An export, opened from disk or from its URL, is read-only (`Store.read_only`): every write raises `PermissionError` before anything is written.

## [0.1.0] - 2026-11-19

The first final release: the 0.1.0 alphas' entries below make up its changes. Since 0.1.0a4:

### Changed

- Requires qcdata 0.24.0 or later; the README's install lines and links point at the final releases.

## [0.1.0a4] - 2026-11-17

### Added

- `get(key, run=...)` returns one named run, given as its id or as the `"<key>/<run>"` of `execution.store_run`, whether it is preferred or not and withdrawn or not, so a result can be cited exactly.

### Changed

- The docs say that concurrent misses of one key each compute, and the store keeps every run.


## [0.1.0a3] - 2026-11-17

### Changed

- `put(output, tags=(), meta=None)` reads the identities from the output, `output.execution.identities` (qcdata's new field, set by the runner on every output), and stores them with it; the `identities` parameter is gone. An output without identities is refused.
- Record format 2: a run's identities live only in its output; `runs()`, the pointer and the index read them there. Records of format 1 are refused.
- The docs say plainly that `get(key)` without identities returns the latest run whatever code made it; the output's `execution.identities` or `get(key, identities)` tells which.

## [0.1.0a2] - 2026-11-17

### Changed

- Record paths are Windows-safe: a key `k1:<64 hex>` lives in `records/k1/<2 hex>/<64 hex>/`, with no colon in any name. Stores written by 0.1.0a1 (`records/<2 hex>/k1:<64 hex>/`) are not read; `verify` reports their directories as not part of the layout.
- Tags may not end with `.` or be a name Windows reserves (`con`, `nul`, `com1`, ...).

### Added

- `qcstore.__version__`.
- `get` marks what it returns with where it was read from, `execution.store_run = "<key>/<run>"` (qcdata's new `ExecutionInfo.store_run`), so a cache hit can be told from a fresh run; `put` removes the field at any depth, so it is never stored.
- The README installs the alpha releases together and shows identities as qccompute records them.

## [0.1.0a1] - 2026-11-17

The first alpha of qcstore: a general store for quantum chemistry results, depending on qcdata only.

### Added

- `Store(uri)`: every run of every calculation, filed under `qcdata.calculation_key(inp)` (the input alone) as plain JSON records, on a local disk or NFS, with many writers at once and no locks. Each run records the numerics identities of the programs that produced it.
- `Store.put(output, identities, tags=(), meta=None)` adds a run and returns its id; it refuses warm-started session frames (`record.warm_start` true).
- `Store.get(key, identities=None, blobs=True)`: the preferred run (the latest success not withdrawn, else the latest run not withdrawn), among the runs made with, or carried to, exactly those identities, or among all runs.
- `Store.runs(key)`: every run with its identities, carries, withdrawal, meta, and the environment it ran in (host, CPU model, devices, libc).
- `Store.blob`, `withdraw`, `tag`, `untag`, `iter` and `copy_to`.
- `Store.carry(runs, identities, evidence)`: declares any selection of runs valid for other identities, with the evidence stored once (`carries/<sha256>.json`) and an empty marker on each run.
- `Store.index()`: an optional SQLite index fed by per-writer journals, with `update`, `rebuild`, `query` and `sql`; columns for identities, carries, tags, meta, the environment and each run's whole input.
- `python -m qcstore verify URI [--repair]`: keys recomputed, records complete, blob and carry digests, pointers consistent.
- `Backend`, the interface a store's files go through, and `LocalBackend` for local disks and NFS.
