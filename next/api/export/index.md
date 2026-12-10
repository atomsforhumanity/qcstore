# Export

```
qcstore export SRC DEST [--tag T | --query JSON | --keys FILE] [options]
```

See [Publishing a store](<https://qcstore.docs.afh.org/next/publishing/index.md>).

Frozen exports: a selection of a store, written once, to publish or archive.

`export` copies the chosen runs of the chosen calculations into a new directory that never changes afterwards. The directory is an ordinary store, read-only, plus:

- a `.listing` file in every directory: its files' names, sizes and sha256, and the sha256 of each subdirectory's `.listing`, so a static file server (which cannot list directories) can serve it to `HttpBackend`, and one root digest pins every byte;
- `manifest.json` at the root: what was selected and how, what was redacted, the counts, and the root digest (the sha256 of the root `.listing`);
- `index.sqlite`, complete, so readers need not build one.

`manifest.json` and `index.sqlite` sit outside the root digest: they hold a creation time and SQLite's own bytes. Everything else is deterministic: the same source, selection and options give byte-identical files.

Redaction (on by default) keeps measured numbers with their hardware and removes what names machines and people: see `export`.

## export

```
export(store: Store, dest: str | Path, *, tags: Iterable[str] = (), query: Mapping[str, Any] | None = None, keys: Iterable[str] | None = None, identities: Mapping[str, str] | None = None, all_runs: bool = False, include_withdrawn: bool = False, all_tags: bool = False, redact: bool = True, keep_extras: Iterable[str] = (), keep_meta: Iterable[str] = (), drop_blobs: Iterable[str] = (), scrub: Mapping[str, str] | None = None, source_id: str | None = None, dry_run: bool = False, check: bool = True) -> dict[str, Any]
```

Write a frozen export of a selection of a store.

The selection picks calculations (keys); the run policy picks their runs. By default each key's preferred run (the latest success not withdrawn, else the latest run not withdrawn) is exported; a key whose runs are all withdrawn is left out.

Redaction rewrites records and text blobs, never inputs, so keys stay the same:

- in every `execution`, at any depth: `scratch_dir` is dropped, `hostname` becomes a stable pseudonym (`host-1`, `host-2`, ... in order of first appearance), and `extras` is emptied except for `keep_extras`; the hardware and the measured numbers (`host_cpu`, `host_mem_gib`, `cpu_model`, `devices`, `threads`, `timings`, peak memory) stay;
- run `meta` is emptied except for `keep_meta`;
- each hostname and scratch directory found is replaced (by its pseudonym, by `<scratch>`) in every string of a record outside `input_data`, and in every text blob that is not an input file;
- withdrawal and carry authors become `user-1`, `user-2`, ...; a carry rewritten gets a new id.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `store` | `Store` | The source store. | *required* |
| `dest` | `str \| Path` | A new directory, or an empty one. | *required* |
| `tags` | `Iterable[str]` | Select the calculations with any of these tags. | `()` |
| `query` | `Mapping[str, Any] \| None` | Select the calculations with a run matching `Index.query` with these arguments (`{"program": "xtb", "success": true}`). | `None` |
| `keys` | `Iterable[str] \| None` | Select these calculations; they are written to `keys.txt`. | `None` |
| `identities` | `Mapping[str, str] \| None` | Export runs valid for these identities only (produced by them or carried to them): one code version per dataset. | `None` |
| `all_runs` | `bool` | Export every run of each key, not only the preferred one. | `False` |
| `include_withdrawn` | `bool` | With `all_runs`, keep withdrawn runs and their markers. | `False` |
| `all_tags` | `bool` | Keep every tag of each key; by default only the selected `tags`. | `False` |
| `redact` | `bool` | Redact as above. | `True` |
| `keep_extras` | `Iterable[str]` | `execution.extras` entries to keep when redacting. | `()` |
| `keep_meta` | `Iterable[str]` | Run `meta` entries to keep when redacting. | `()` |
| `drop_blobs` | `Iterable[str]` | Leave out logs and files whose path in the output matches one of these globs (`logs`, `*.logs`, `results.files.*`). Input files and arrays are never left out. | `()` |
| `scrub` | `Mapping[str, str] \| None` | Regular expressions (Python's `re`) by label, to replace by `<scrubbed>` in every string of a record outside `input_data`, in withdrawal reasons and carry evidence, and in every text blob that is not an input file: for what a program records that redaction does not know of (`{"build-paths": "/opt/builds/[^ ]*"}`). Applied with or without `redact`. The manifest records each label and how many matches it replaced, never the pattern, which may itself name what it hides. | `None` |
| `source_id` | `str \| None` | An opaque name for the source, recorded in the manifest; never a path. | `None` |
| `dry_run` | `bool` | Write nothing; return the manifest the export would have, without its digests. | `False` |
| `check` | `bool` | Run `verify` on the export and raise if it finds a problem. | `True` |

Returns:

| Type | Description |
| --- | --- |
| `dict[str, Any]` | The manifest, as written to `manifest.json`. |

Raises:

| Type | Description |
| --- | --- |
| `ValueError` | More than one selection, an invalid key or tag, `dest` not empty, or (with `check`) a problem in the written export. |
