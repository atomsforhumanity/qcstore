# Index

An optional SQLite index of a store, for questions across calculations.

The index is a cache: the store's files are the truth, and `Index.rebuild` remakes the index from them. `Index.update` instead reads the journal lines it has not seen and re-reads from the store every key they name, so updating and rebuilding end with the same index (a journal line only says which key changed; the rows always come from the store).

Tables:

- `runs`: one row per run: `key`, `run`, `time` (UTC, ISO 8601), `program`, `version` (as the output reports it), `calctype`, `method`, `basis`, `formula`, `success`, `error_kind`, `wall_time` (s), `identities` (JSON), `withdrawn`, `preferred` (the run `Store.get` returns without identities), `input` (the input as JSON, files left out), and the environment it ran in, as its output reports it: `host`, `cpu_model`, `devices` (JSON list) and `libc`.
- `carries`: `key`, `run`, `carry` (its id), `identities` (JSON), `evidence` (JSON), `time`: one row per run carried.
- `tags`: `key`, `tag`.
- `meta`: `key`, `run`, `name`, `value` (strings and numbers as they are; lists and objects as JSON).

Query JSON columns with SQLite's JSON functions: `json_extract(identities, '$.tblite') = '0.8.0'`, `json_extract(input, '$.keywords.maxiter')`.

## qcstore.Index

```
Index(store: Store, path: Path, *, frozen: bool = False)
```

A store's SQLite index; `Store.index` opens one, up to date.

Each method opens its own connection, so an index may be used from several threads and processes at once (on a local disk: SQLite's locks need one).

Attributes:

| Name | Type | Description |
| --- | --- | --- |
| `store` |  | The store indexed. |
| `path` |  | The SQLite file. |

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `store` | `Store` | The store. | *required* |
| `path` | `Path` | The SQLite file. | *required* |
| `frozen` | `bool` | The store never changes (an export): an index of this schema is complete and opened without writing to it; `update` does nothing. | `False` |

### query

```
query(*, tag: str | None = None, identities: Mapping[str, str] | None = None, **columns: Any) -> list[dict[str, Any]]
```

Runs whose columns equal the values given, oldest first within each key.

Parameters:

| Name | Type | Description | Default |
| --- | --- | --- | --- |
| `tag` | `str \| None` | Only calculations with this tag. | `None` |
| `identities` | `Mapping[str, str] \| None` | Only runs valid under these numerics, produced by them or carried to them: `{"tblite": "0.8.0"}` matches every run whose tblite numerics is 0.8.0, whatever its other programs'. | `None` |
| `**columns` | `Any` | Values of the `runs` columns (`program="xtb"`, `success=True`, `preferred=True`); None matches NULL. | `{}` |

Returns:

| Type | Description |
| --- | --- |
| `list[dict[str, Any]]` | One dict per run, with `identities`, `input` and `devices` parsed |
| `list[dict[str, Any]]` | from JSON. |

Raises:

| Type | Description |
| --- | --- |
| `ValueError` | An unknown column, or a program name holding `"`. |

### rebuild

```
rebuild() -> None
```

Remake the index from every run in the store.

### sql

```
sql(text: str, params: Sequence[Any] | Mapping[str, Any] = ()) -> list[dict[str, Any]]
```

Run a read-only SQL query; return one dict per row, by column name.

> [!NOTE]
>
> **Example**
>
> How many calculations per molecule:
>
> ```
> index.sql(
>     "SELECT formula, COUNT(DISTINCT key) AS n FROM runs "
>     "GROUP BY formula ORDER BY n DESC"
> )
> ```

### update

```
update() -> None
```

Bring the index up to date: re-read every key the new journal lines name.
