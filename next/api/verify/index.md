# Verify

```
qcstore verify URI [--repair]
```

Check a store's files: records complete and consistent, blobs intact, pointers right.

## Report

```
Report(keys: int = 0, runs: int = 0, incomplete: list[str] = list(), problems: list[str] = list(), repaired: list[str] = list())
```

What `verify` found.

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `keys` | `int` | Calculations checked. |
| `runs` | `int` | Complete runs checked. |
| `incomplete` | `list[str]` | Runs without `record.json`: being written, or their writer died. Readers ignore them; they are not problems. |
| `problems` | `list[str]` | Everything wrong, one message each. |
| `repaired` | `list[str]` | Pointers rewritten (with `repair`). |

## verify

```
verify(store: Store, *, repair: bool = False) -> Report
```

Check every run of every calculation in a store.

For each complete run: its record names its key and run, its output loads (every blob and array file matching its sha256), the key recomputed from its input is the key it is filed under, its output names its identities, and each of its carries' files matches its sha256. For each key: `current.json` names the runs the rules prefer.

For an export (a store with `manifest.json`, on disk or over HTTP), also: every directory's `.listing` names exactly its files and subdirectories, with their sizes and sha256; the root `.listing`'s sha256 is the manifest's root digest; the index matches its sha256; and the manifest's counts of keys and runs are right.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `store` | `Store` | The store. | *required* |
| `repair` | `bool` | Rewrite each `current.json` that is missing or wrong (a writer died between storing a run and updating the pointer). Nothing else is changed. | `False` |

Returns:

| Type | Description |
| --- | --- |
| `Report` | The report. |
