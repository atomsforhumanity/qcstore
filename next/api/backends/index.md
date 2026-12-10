# Backends

## qcstore.Backend

The operations a store needs of the medium holding its files.

Paths are relative POSIX paths. Names starting with `.` are the backend's own (temporary files) and never listed.

### append

```
append(path: str, data: bytes) -> None
```

Append bytes to a file, creating it; each call's bytes stay contiguous.

### delete

```
delete(path: str) -> None
```

Remove a file if it exists.

### exists

```
exists(path: str) -> bool
```

Whether a file or directory exists.

### get

```
get(path: str, start: int = 0) -> bytes
```

Return a file's bytes from offset `start` to its end.

Raises:

| Type | Description |
| --- | --- |
| `FileNotFoundError` | No such file. |

### list

```
list(path: str) -> list[str]
```

The names directly inside a directory, sorted; empty if it does not exist.

### put

```
put(path: str, data: bytes, *, replace: bool = False) -> None
```

Write a file atomically, creating its directories.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `path` | `str` | The file. | *required* |
| `data` | `bytes` | Its contents. | *required* |
| `replace` | `bool` | Replace the file if it exists. Otherwise an existing file is left as it is and `FileExistsError` raised: of two writers creating the same file, exactly one succeeds. | `False` |

Raises:

| Type | Description |
| --- | --- |
| `FileExistsError` | The file exists and `replace` is False. |

## qcstore.LocalBackend

```
LocalBackend(root: str | PathLike[str])
```

Files in a directory on a local disk or a network filesystem (NFS).

Writes go to a hidden temporary file beside the target, are flushed to disk, and are then renamed into place (to replace) or hard-linked into place (to create exclusively). Both are atomic on POSIX filesystems and on NFS, so concurrent writers on several machines need no locks.

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `root` | `Path` | The store's directory. |

### append

```
append(path: str, data: bytes) -> None
```

Append bytes with one write to a file opened for appending.

### delete

```
delete(path: str) -> None
```

Remove a file if it exists.

### exists

```
exists(path: str) -> bool
```

Whether a file or directory exists.

### get

```
get(path: str, start: int = 0) -> bytes
```

Return a file's bytes from offset `start` to its end.

### list

```
list(path: str) -> list[str]
```

The visible names directly inside a directory (`""`: the root), sorted.

### put

```
put(path: str, data: bytes, *, replace: bool = False) -> None
```

Write a file atomically: a flushed temporary file, renamed or linked in.

## qcstore.HttpBackend

```
HttpBackend(url: str, *, cache: str | PathLike[str] | None | bool = True, timeout: float = 60.0, retries: int = 3)
```

A frozen export served over HTTP or HTTPS, read-only.

`list` reads a directory's `.listing`; `exists` looks a name up in its parent's listing (so directories, which object stores cannot answer HEAD for, exist too); `get` fetches a file and checks it against its listing. Writes raise `PermissionError`.

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `url` |  | The store's root URL, ending in `/`. |
| `read_only` |  | Always True. |

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `url` | `str` | The store's root: the directory holding `manifest.json`. | *required* |
| `cache` | `str \| PathLike[str] \| None \| bool` | True for the default cache directory (`QCSTORE_CACHE`, else `~/.cache/qcstore`; `QCSTORE_CACHE=0` turns it off), a directory, or False/None for no cache on disk. | `True` |
| `timeout` | `float` | Seconds to wait for each request. | `60.0` |
| `retries` | `int` | Attempts per request on network errors and server errors (5xx). | `3` |

### cache\_dir

```
cache_dir: Path | None
```

This export's directory in the cache, by its root digest; None without one.

### manifest

```
manifest: dict[str, Any]
```

The export's `manifest.json`, fetched once per backend.

### append

```
append(path: str, data: bytes) -> None
```

Refuse: an export is read-only.

### delete

```
delete(path: str) -> None
```

Refuse: an export is read-only.

### exists

```
exists(path: str) -> bool
```

Whether a file or directory is in the export: its parent's listing says.

### get

```
get(path: str, start: int = 0) -> bytes
```

Return a file's bytes from offset `start`, checked against its listing.

Raises:

| Type | Description |
| --- | --- |
| `FileNotFoundError` | No such file in the export. |
| `ValueError` | The bytes do not match the listing's size or sha256. |

### list

```
list(path: str) -> list[str]
```

The names directly inside a directory, sorted; empty if it does not exist.

### local\_index

```
local_index() -> Path
```

A local copy of the export's `index.sqlite`, downloaded once and checked.

Returns:

| Type | Description |
| --- | --- |
| `Path` | The file's path: in the cache, or in a temporary directory without one. It |
| `Path` | does not exist if the export ships no index; `Store.index` then builds it. |

### put

```
put(path: str, data: bytes, *, replace: bool = False) -> None
```

Refuse: an export is read-only.
