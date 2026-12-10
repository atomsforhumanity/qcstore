# Store

## qcstore.Store

```
Store(uri: str | PathLike[str] | Backend)
```

Every run of every calculation, under its key.

> [!NOTE]
>
> **Example**
>
> ```
> store = Store("./store")
> run = store.put(output, tags=["screen"])  # output.execution.identities
> store.get(store.key(inp), {"tblite": "0.8.0"})
> ```

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `backend` | `Backend` | Where the files live. |

A store published by `qcstore export` opens from its URL (`https://...`), read-only; so does an export on disk (a directory with `manifest.json`).

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `uri` | `str \| PathLike[str] \| Backend` | A directory (a path or a `file://` URI), local or on NFS, made on the first write; an export's `http://` or `https://` URL; or a `Backend`. | *required* |

Raises:

| Type | Description |
| --- | --- |
| `ValueError` | A URI scheme without a backend. |

### read\_only

```
read_only: bool
```

Whether the store refuses writes: an export, on disk or over HTTP.

### blob

```
blob(key: str, path: str, run: str | None = None) -> bytes
```

Read one log or file of a run, without loading anything else.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `key` | `str` | The calculation's key. | *required* |
| `path` | `str` | The blob's path in the output: `"logs"`, `"results.files.orca.gbw"`, `"results.frames.3.logs"`, `"input_data.files.input.xyz"`. | *required* |
| `run` | `str \| None` | The run; None for the preferred one. | `None` |

Returns:

| Type | Description |
| --- | --- |
| `bytes` | The bytes (text is UTF-8). |

Raises:

| Type | Description |
| --- | --- |
| `KeyError` | No such run or blob. |

### carry

```
carry(runs: Iterable[tuple[str, str]], identities: Identities, evidence: Mapping[str, Any]) -> str
```

Declare runs valid for other identities too, citing the evidence once.

A carry asserts that each run's whole output, `record` included, is what the code of the new identities would produce for its input, within the calculation's accuracy. Carry after a release that changes no results, with evidence that it does not (a benchmark rerun); a release that changes the shape of `record` cannot be carried. Lookups under the new identities then reuse the runs. Nothing is copied: the carry is one file, `carries/<id>.json`, and each run gets an empty marker naming it.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `runs` | `Iterable[tuple[str, str]]` | `(key, run)` pairs: from `runs`, `iter`, or an index query. | *required* |
| `identities` | `Identities` | The identities the runs are also valid for. | *required* |
| `evidence` | `Mapping[str, Any]` | JSON: what was compared, and how closely it agreed. | *required* |

Returns:

| Type | Description |
| --- | --- |
| `str` | The carry's id: the sha256 of its file. |

Raises:

| Type | Description |
| --- | --- |
| `KeyError` | A run that is not in the store; nothing is carried then. |
| `ValueError` | No runs, or `evidence` is not JSON. |
| `TypeError` | `identities` are not strings to strings. |

### copy\_to

```
copy_to(other: Store, keys: Iterable[str] | None = None) -> int
```

Copy runs into another store, unchanged: ids, times and contents.

Runs the other store has are skipped, but their withdrawals and carries are copied, as are the keys' tags, so the other store prefers the same runs.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `other` | `Store` | The destination. | *required* |
| `keys` | `Iterable[str] \| None` | The calculations to copy; None for all. | `None` |

Returns:

| Type | Description |
| --- | --- |
| `int` | The number of runs copied. |

### get

```
get(key: str, identities: Identities | None = None, *, run: str | None = None, blobs: bool = True) -> Output | None
```

Return the preferred run's output, or one named run's; None if there is none.

The preferred run is the latest success not withdrawn, else the latest run not withdrawn. Without `identities` that is the latest run whatever code made it: the returned output's `execution.identities` says which. With `identities`, only runs produced by exactly those identities, or carried to them, count. A carried run keeps the identities that produced it.

With `run`, that run is returned whether it is preferred or not, withdrawn or not: a citation of a run (an output's `execution.store_run`) reads back exactly what was cited. `runs` says whether it was withdrawn.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `key` | `str` | The calculation's key. | *required* |
| `identities` | `Identities \| None` | The numerics identity of each program the input names, as the caller would run them now; None for any. | `None` |
| `run` | `str \| None` | A run of the key: its id, or `"<key>/<run>"` as in `execution.store_run`. Not with `identities`. | `None` |
| `blobs` | `bool` | Load logs and files. False leaves them out (`logs` None, `files` empty) and reads only the record and its arrays. | `True` |

Returns:

| Type | Description |
| --- | --- |
| `Output \| None` | The output as stored, with `execution.store_run` set to `"<key>/<run>"`: |
| `Output \| None` | where it was read from. None if there is none (or no such run). |

Raises:

| Type | Description |
| --- | --- |
| `ValueError` | `key` is not a key; `run` is not a run id, or names another key; or both `run` and `identities` are given. |

### index

```
index(path: str | PathLike[str] | None = None) -> Index
```

Open the store's SQLite index, brought up to date from the journals.

An export ships its index, complete: it is opened as it is, never updated. Over HTTP it is downloaded once into the cache.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `path` | `str \| PathLike[str] \| None` | The index file; by default `index.sqlite` in a local store's directory, or for an export over HTTP its index in the cache. SQLite needs a local disk: for a store on NFS, pass a path on a local disk. | `None` |

Returns:

| Type | Description |
| --- | --- |
| `Index` | The index. |

### iter

```
iter() -> Iterator[str]
```

Every key with at least one complete run, in key order.

### key

```
key(inp: Input) -> str
```

The key a calculation is filed under: qcdata's `calculation_key`.

### put

```
put(output: Output, *, tags: Iterable[str] = (), meta: Mapping[str, Any] | None = None) -> str
```

Add a run under the key of `output.input_data`.

The run is filed under the identities of the code that produced it, `output.execution.identities` (`{program: numerics}`), which the runner sets on every output, and is found again under exactly these. They are stored with the output. `execution.store_run` says where an output was read from, so it is never stored, at any depth.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `output` | `Output` | The calculation's output, successful or not, with its identities. | *required* |
| `tags` | `Iterable[str]` | Tags for the key. | `()` |
| `meta` | `Mapping[str, Any] \| None` | JSON metadata stored with the run. | `None` |

Returns:

| Type | Description |
| --- | --- |
| `str` | The new run's id. |

Raises:

| Type | Description |
| --- | --- |
| `ValueError` | `output` has no identities; or it is a session frame (`record.warm_start` true): a warm start can reach another solution than the input alone, so it is not that input's result. Or a tag is invalid, or `meta` is not JSON. |

### runs

```
runs(key: str) -> list[Run]
```

Every complete run of a calculation, oldest first.

Raises:

| Type | Description |
| --- | --- |
| `ValueError` | `key` is not a key. |

### tag

```
tag(key: str, *tags: str) -> None
```

Add tags to a calculation; tags already there stay.

Raises:

| Type | Description |
| --- | --- |
| `KeyError` | The store has no run of this calculation. |
| `ValueError` | A tag is not 1-64 of `a-z0-9._-` without a dot at either end, or is a name Windows reserves. |

### untag

```
untag(key: str, *tags: str) -> None
```

Remove tags from a calculation; tags not there are ignored.

### withdraw

```
withdraw(key: str, run: str, reason: str) -> None
```

Withdraw a run: it stops being preferred, and nothing is deleted.

Withdrawing a withdrawn run keeps the first withdrawal.

Raises:

| Type | Description |
| --- | --- |
| `KeyError` | No such run. |

## qcstore.Run

```
Run(id: str, time: datetime, success: bool, error_kind: str | None, identities: dict[str, str], carries: list[Carry], withdrawn: Withdrawal | None, meta: dict[str, Any], program_version: str | None, host: str | None, cpu_model: str | None, devices: list[str], libc: str | None)
```

One run of a calculation, as `Store.runs` lists it.

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `id` | `str` | The run id: its UTC time and a random suffix. |
| `time` | `datetime` | When it was stored (UTC). |
| `success` | `bool` | Whether the calculation succeeded. |
| `error_kind` | `str \| None` | The kind of failure, for a failed run. |
| `identities` | `dict[str, str]` | The numerics identity of each program that produced it. |
| `carries` | `list[Carry]` | The other identities it was carried to. |
| `withdrawn` | `Withdrawal \| None` | Why it was withdrawn, if it was. |
| `meta` | `dict[str, Any]` | What the writer stored with it. |
| `program_version` | `str \| None` | The program version its output reports. |
| `host` | `str \| None` | The machine it ran on, as its output reports. |
| `cpu_model` | `str \| None` | The machine's CPU model, as its output reports. |
| `devices` | `list[str]` | The GPU devices it ran with, as its output reports. |
| `libc` | `str \| None` | The C library version it ran with, as its output reports. |

## qcstore.Withdrawal

```
Withdrawal(by: str, time: datetime, reason: str)
```

Why a run stopped being preferred.

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `by` | `str` | The user who withdrew it. |
| `time` | `datetime` | When (UTC). |
| `reason` | `str` | Why. |

## qcstore.Carry

```
Carry(id: str, identities: dict[str, str], evidence: dict[str, Any], by: str, time: datetime)
```

Runs declared valid for other identities: new code, same results.

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `id` | `str` | The sha256 of the carry's file, `carries/<id>.json`. |
| `identities` | `dict[str, str]` | The identities the runs are also valid for, `{program: numerics}`. |
| `evidence` | `dict[str, Any]` | Why: what was compared, and how closely it agreed. |
| `by` | `str` | The user who carried them. |
| `time` | `datetime` | When (UTC). |
