# Publishing a store

A store can be published as a dataset: `qcstore export` writes a frozen, redacted copy
of a selection, which any static file server (or object store) can serve, and anyone
can open from its URL:

```python
from qcstore import Store

store = Store("https://datasets.example.org/water/v2/store/")
for row in store.index().query(tag="screen", success=True):
    output = store.get(row["key"], run=row["run"])
```

## Export

```sh
qcstore export ./store ./water/v2/store --tag screen
qcstore export ./store ./out --query '{"program": "xtb", "success": true}'
qcstore export ./store ./out --keys keys.txt --identities '{"xtb": "6.7.1"}'
qcstore export ./store ./out --tag screen --dry-run    # counts and bytes only
```

**What is selected.** One of `--tag` (repeatable), `--query` (the arguments of
`Index.query`, as JSON: it selects every key with a matching run) or `--keys` (a file
of keys, shipped in the export as `keys.txt`); nothing selects every key.

**Which runs.** Each selected key's preferred run by default: the latest success not
withdrawn, else the latest run not withdrawn. `--identities` takes the preferred run
valid for one identity set (produced by it or carried to it), so a dataset comes from
one code version. `--all-runs` takes every run not withdrawn, and with
`--include-withdrawn` the withdrawn runs and their markers too. Carries come along
with the runs they name.

**Tags.** Only the selected tags; `--all-tags` keeps every tag of each key.

**Redaction**, on by default (`--no-redact` turns it off). Records and text blobs are
rewritten; inputs never are, so keys stay the same:

- in every `execution`: `scratch_dir` is dropped, `hostname` becomes a stable pseudonym
  (`host-1`, `host-2`, ... in order of first appearance, so runs from one machine still
  group), and `extras` is emptied except for the names given with `--keep-extras`;
- the hardware and the measured numbers stay: `host_cpu`, `host_mem_gib`, `cpu_model`,
  `devices`, `threads`, `timings`, `wall_time` and peak memory;
- run `meta` is emptied except for the names given with `--keep-meta`;
- every hostname and scratch directory found is replaced in the records' other strings
  (error messages, tracebacks) and in text logs and files, except input files;
- the authors of withdrawals and carries become `user-1`, `user-2`, ...

**Scrubbing.** `--scrub LABEL=REGEX` (repeatable, Python's `re`) replaces every match
with `<scrubbed>` in the same places: the records' strings outside `input_data`,
withdrawal reasons, carry evidence and text blobs that are not input files. Use it for
what a program records that redaction cannot know of, such as build paths or registry
addresses: `--scrub 'build-paths=/opt/builds/[^ "]*'`. It applies with or without
redaction. The manifest records each label and how many matches it replaced, never the
pattern, which may itself name what it hides; `--dry-run` reports the same counts, so a
pattern that matches nothing shows before anything is written.

Redaction and scrubbing replace only what they are told about. Scan an export before
publishing it: an input that holds a path is left as it is, because the key hashes the
input.

**Blobs.** `--drop-blobs GLOB` (repeatable) leaves out logs and files whose path in the
output matches: `logs` (the top-level log), `*logs` (every log), `results.files.*`.
Input files and arrays are always kept.

`--source-id NAME` records an opaque name for the source. The export runs
`qcstore verify` on itself before it returns.

## What an export holds

```text
water/v2/store/
  manifest.json      what was selected and how, the redactions, the counts, the root digest
  index.sqlite       the index, complete
  keys.txt           the keys asked for (with --keys)
  .listing           this directory's files and subdirectories, with sizes and sha256
  records/...        the store's own layout, a .listing in every directory
  carries/...
  journals/export/journal.jsonl
```

An export is a store. Opened from disk or from its URL it is read-only: every write
raises `PermissionError`. To build on a published selection, copy it into a store of
your own: `Store(url).copy_to(Store("./mine"), keys)`.

**Listings.** HTTP cannot list a directory, so every directory has a `.listing`: one
JSON entry per line, sorted by name, with each file's `size` and `sha256` and each
subdirectory's `.listing` sha256. A static server needs nothing else.

**One digest.** The root `.listing`'s sha256 is the export's root digest, in
`manifest.json` as `root`. Through the listings it pins every byte of the store, so
one number identifies a dataset release. `manifest.json` and `index.sqlite` are outside
the digest (they hold a creation time and SQLite's bytes). The index's sha256 is in the
manifest. Exports are deterministic: the same source, selection and options give the
same files and the same root digest.

**Counts.** `manifest.json` counts keys, runs, blobs and bytes (of records and blobs),
in total, per identity set and per program, calctype, method and basis.

## Reading over HTTP

`Store("https://...")` opens an export through `HttpBackend`, using the standard library
only:

- `list` reads a directory's `.listing`; `exists` looks a name up in its parent's
  listing, so no HEAD requests are made and directories (which object stores do not
  have) exist too;
- every file read is checked against its listing's size and sha256;
- files are cached under `~/.cache/qcstore/exports/<root digest>/`, so each is
  fetched once; `QCSTORE_CACHE=0` turns the cache off, `QCSTORE_CACHE=<directory>`
  moves it;
- `store.index()` downloads `index.sqlite` once and opens it as it is;
- `qcstore verify URL` checks a published export end to end.

**Serving.** Serve the export's files as they are, under a versioned path that never
changes (`/water/v2/store/`), with `Cache-Control: immutable`; point an unversioned
path at the latest version with a redirect, never by serving its files. Blob file names
contain `%` (`output.results.files.a%2Etxt`): store the objects under their names as
they are; clients request them URL-encoded (`%25`).
