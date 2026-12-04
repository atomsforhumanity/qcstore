import json
from pathlib import Path

import pytest

from qcstore import Store, export, verify
from qcstore.__main__ import main
from qcstore.store import _key_dir
from tests import outputs
from tests.outputs import XTB, ran, unmarked

SCRATCH = "/scratch/alice/run-17"


def located(output, host="node7"):
    """An output as a cluster job returns it: a host, a scratch dir, extras."""
    execution = output.execution.model_copy(
        update={
            "hostname": host,
            "scratch_dir": SCRATCH,
            "extras": {"slurm_job": "4242", "queue": "gpu"},
            "host_cpu": 32,
            "threads": 8,
        }
    )
    logs = f"running on {host} in {SCRATCH}/tmp\n"
    return output.model_copy(update={"execution": execution, "logs": logs})


@pytest.fixture
def source(tmp_path: Path) -> Store:
    store = Store(tmp_path / "source")
    store.put(
        ran(located(outputs.energy(0)), XTB),
        tags=["screen", "internal-x"],
        meta={"submitted_by": "alice", "campaign": "c1"},
    )
    store.put(ran(located(outputs.energy(0, success=False), "node8"), XTB))
    store.put(ran(located(outputs.energy(1)), {"xtb": "6.8.0"}), tags=["screen"])
    store.put(ran(outputs.optimization(), {"qcopt": "3", "xtb": "6.7.1"}), tags=["opt"])
    store.put(ran(outputs.hessian(), XTB), tags=["screen"])
    return store


def key(i: int) -> str:
    return Store.key(None, outputs.energy_input(i))  # type: ignore[arg-type]


def tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name not in ("manifest.json", "index.sqlite")
    }


# ---------------------------------------------------------------- selection and runs


def test_export_by_tag_takes_each_keys_preferred_run(source, tmp_path):
    manifest = export(source, tmp_path / "out", tags=["screen"])
    out = Store(tmp_path / "out")
    hessian_key = source.key(outputs.hessian().input_data)
    assert sorted(out.iter()) == sorted([key(0), key(1), hessian_key])
    assert [r.success for r in out.runs(key(0))] == [
        True
    ]  # the failure is not preferred
    assert manifest["counts"]["keys"] == 3 and manifest["counts"]["runs"] == 3
    assert manifest["selection"] == {"tags": ["screen"]}
    assert manifest["runs"] == {
        "policy": "preferred",
        "identities": None,
        "include_withdrawn": False,
    }
    assert verify(out).problems == []


def test_only_the_selected_tags_are_kept_unless_asked(source, tmp_path):
    export(source, tmp_path / "a", tags=["screen"])
    export(source, tmp_path / "b", tags=["screen"], all_tags=True)
    assert Store(tmp_path / "a").backend.list(f"{_key_dir(key(0))}/tags") == ["screen"]
    assert Store(tmp_path / "b").backend.list(f"{_key_dir(key(0))}/tags") == [
        "internal-x",
        "screen",
    ]


def test_identities_pick_one_code_version(source, tmp_path):
    manifest = export(source, tmp_path / "out", identities={"xtb": "6.8.0"})
    out = Store(tmp_path / "out")
    assert list(out.iter()) == [key(1)]
    assert manifest["counts"]["by_identities"] == [
        {"identities": {"xtb": "6.8.0"}, "keys": 1, "runs": 1}
    ]


def test_all_runs_and_withdrawn_runs(source, tmp_path):
    runs = source.runs(key(0))
    source.withdraw(key(0), runs[0].id, "bad geometry on node7")
    export(source, tmp_path / "pref", keys=[key(0)])
    export(source, tmp_path / "all", keys=[key(0)], all_runs=True)
    export(
        source, tmp_path / "wd", keys=[key(0)], all_runs=True, include_withdrawn=True
    )
    assert [r.success for r in Store(tmp_path / "pref").runs(key(0))] == [False]
    assert [r.id for r in Store(tmp_path / "all").runs(key(0))] == [runs[1].id]
    withdrawn = Store(tmp_path / "wd").runs(key(0))
    assert [r.id for r in withdrawn] == [runs[0].id, runs[1].id]
    assert withdrawn[0].withdrawn.reason == "bad geometry on host-1"
    assert withdrawn[0].withdrawn.by == "user-1"
    assert Store(tmp_path / "wd").get(key(0)).execution.store_run.endswith(runs[1].id)


def test_a_key_whose_runs_are_all_withdrawn_is_left_out(source, tmp_path):
    run = source.runs(key(1))[0]
    source.withdraw(key(1), run.id, "wrong")
    export(source, tmp_path / "out", tags=["screen"])
    assert key(1) not in set(Store(tmp_path / "out").iter())


def test_keys_are_shipped_with_their_digest(source, tmp_path):
    manifest = export(source, tmp_path / "out", keys=[key(1), key(0), key(1)])
    text = (tmp_path / "out" / "keys.txt").read_text()
    assert text == f"{min(key(0), key(1))}\n{max(key(0), key(1))}\n"
    assert manifest["selection"]["keys"]["count"] == 2
    import hashlib

    assert (
        manifest["selection"]["keys"]["sha256"]
        == hashlib.sha256(text.encode()).hexdigest()
    )


def test_carries_of_exported_runs_come_along(source, tmp_path):
    run = source.runs(key(1))[0]
    carry = source.carry([(key(1), run.id)], {"xtb": "6.9.0"}, {"rmsd": 0.0})
    export(source, tmp_path / "out", keys=[key(1)])
    out = Store(tmp_path / "out")
    [carried] = out.runs(key(1))[0].carries
    assert carried.id != carry  # its author was redacted, so its bytes changed
    assert carried.by == "user-1" and carried.evidence == {"rmsd": 0.0}
    assert out.get(key(1), {"xtb": "6.9.0"}) is not None
    assert verify(out).problems == []


def test_one_selection_at_a_time(source, tmp_path):
    with pytest.raises(ValueError, match="one of"):
        export(source, tmp_path / "out", tags=["screen"], keys=[key(0)])


def test_the_destination_must_be_new_or_empty(source, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "x").write_text("x")
    with pytest.raises(ValueError, match="not empty"):
        export(source, tmp_path / "out")


# ---------------------------------------------------------------- redaction


def test_redaction_keeps_numbers_and_hardware_and_removes_names(source, tmp_path):
    export(source, tmp_path / "out", keys=[key(0)], keep_meta=["campaign"])
    out = Store(tmp_path / "out")
    got = out.get(key(0))
    before = source.get(key(0))
    assert got.input_data == before.input_data and out.key(got.input_data) == key(0)
    assert got.results == before.results
    execution = got.execution
    assert execution.hostname == "host-1"
    assert execution.scratch_dir is None
    assert execution.extras == {}
    assert (execution.host_cpu, execution.threads, execution.cpu_model) == (
        32,
        8,
        "AMD EPYC 9654",
    )
    assert execution.wall_time == before.execution.wall_time
    assert got.logs == "running on host-1 in <scratch>/tmp\n"
    assert out.runs(key(0))[0].meta == {"campaign": "c1"}
    raw = b"".join(tree(tmp_path / "out").values())
    assert b"node7" not in raw and b"alice" not in raw


def test_extras_can_be_kept(source, tmp_path):
    export(source, tmp_path / "out", keys=[key(0)], keep_extras=["queue"])
    assert Store(tmp_path / "out").get(key(0)).execution.extras == {"queue": "gpu"}


def test_pseudonyms_are_stable_across_runs(source, tmp_path):
    export(source, tmp_path / "out", keys=[key(0), key(1)], all_runs=True)
    out = Store(tmp_path / "out")
    hosts = {
        k: [out.get(k, run=r.id).execution.hostname for r in out.runs(k)]
        for k in (key(0), key(1))
    }
    first, second = sorted([key(0), key(1)])
    assert hosts[first][0] == "host-1"
    assert set(hosts[key(0)]) == {"host-1", "host-2"}
    assert hosts[key(1)] == ["host-1"]  # node7 again


def test_no_redact_copies_records_unchanged(source, tmp_path):
    export(source, tmp_path / "out", keys=[key(0)], redact=False)
    out = Store(tmp_path / "out")
    assert unmarked(out.get(key(0))) == unmarked(source.get(key(0)))
    assert out.runs(key(0))[0].meta == {"submitted_by": "alice", "campaign": "c1"}


def test_input_files_and_arrays_are_never_touched(source, tmp_path):
    export(source, tmp_path / "out", drop_blobs=["*"])
    out = Store(tmp_path / "out")
    opt = outputs.optimization()
    got = out.get(out.key(opt.input_data))
    assert got.input_data == opt.input_data  # its files too
    assert got.logs is None and got.results.files == {}
    assert got.results.frames[0].logs is None
    hess = outputs.hessian()
    assert (
        out.get(out.key(hess.input_data)).results.hessian == hess.results.hessian
    ).all()
    assert verify(out).problems == []


def test_drop_blobs_matches_paths(source, tmp_path):
    export(source, tmp_path / "out", tags=["opt"], drop_blobs=["logs"])
    got = Store(tmp_path / "out").get(source.key(outputs.optimization().input_data))
    assert got.logs is None
    assert got.results.frames[1].logs == "gradient 1\n"
    assert got.results.files["trajectory.xyz"] == "3\n\nO 0 0 0\n"


# ---------------------------------------------------------------- the frozen export


def test_an_export_is_read_only(source, tmp_path):
    export(source, tmp_path / "out")
    out = Store(tmp_path / "out")
    assert out.read_only and not source.read_only
    with pytest.raises(PermissionError, match="frozen export"):
        out.put(ran(outputs.energy(5), XTB))
    with pytest.raises(PermissionError):
        out.tag(key(0), "more")
    with pytest.raises(PermissionError):
        source.copy_to(out)
    with pytest.raises(PermissionError):
        verify(out, repair=True)


def test_the_shipped_index_is_complete_and_left_unchanged(source, tmp_path):
    manifest = export(source, tmp_path / "out", tags=["screen"])
    index_file = tmp_path / "out" / "index.sqlite"
    before = index_file.read_bytes()
    index = Store(tmp_path / "out").index()
    assert {row["key"] for row in index.query(tag="screen")} == {
        key(0),
        key(1),
        source.key(outputs.hessian().input_data),
    }
    assert {row["host"] for row in index.query()} == {"host-1", None}
    assert index_file.read_bytes() == before
    assert manifest["index"]["size"] == len(before)


def test_exports_are_deterministic(source, tmp_path):
    a = export(source, tmp_path / "a", tags=["screen"], all_runs=True)
    b = export(source, tmp_path / "b", tags=["screen"], all_runs=True)
    assert tree(tmp_path / "a") == tree(tmp_path / "b")
    assert a["root"] == b["root"]


def test_listings_and_the_manifest(source, tmp_path):
    manifest = export(source, tmp_path / "out", tags=["screen"], source_id="ds-store-1")
    root = json.loads((tmp_path / "out" / ".listing").read_text())
    names = [e["name"] for e in root["entries"]]
    assert names == ["journals", "records"]  # manifest.json and index.sqlite outside
    import hashlib

    digest = hashlib.sha256((tmp_path / "out" / ".listing").read_bytes()).hexdigest()
    assert manifest["root"] == digest
    on_disk = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert on_disk == manifest
    assert manifest["source_id"] == "ds-store-1"
    assert manifest["redaction"]["enabled"] and manifest["redaction"]["hosts"] == 1
    assert {row["program"] for row in manifest["counts"]["by_model"]} == {"xtb"}


def test_a_dry_run_writes_nothing_and_counts_the_same(source, tmp_path):
    dry = export(source, tmp_path / "dry", tags=["screen"], dry_run=True)
    real = export(source, tmp_path / "out", tags=["screen"])
    assert not (tmp_path / "dry").exists()
    assert dry["counts"] == real["counts"] and dry["root"] is None


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (lambda out: _blob(out).write_text("changed"), "does not match"),
        (lambda out: (out / "records" / "stray.txt").write_text("x"), "not listed"),
        (lambda out: (out / ".listing").write_text('{"entries": []}'), "root"),
    ],
)
def test_verify_finds_a_damaged_export(source, tmp_path, damage, message):
    export(source, tmp_path / "out", tags=["screen"])
    damage(tmp_path / "out")
    problems = verify(Store(tmp_path / "out")).problems
    assert any(message in p for p in problems), problems


def _blob(out: Path) -> Path:
    return next(p for p in out.rglob("output.logs"))


def test_the_command_line(source, tmp_path, capsys):
    status = main(
        [
            "export",
            str(source.backend.root),  # type: ignore[attr-defined]
            str(tmp_path / "out"),
            "--tag",
            "screen",
            "--drop-blobs",
            "logs",
            "--keep-meta",
            "campaign",
        ]
    )
    assert status == 0
    assert "3 calculations, 3 runs" in capsys.readouterr().out
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["dropped_blobs"] == ["logs"]
    assert main(["verify", str(tmp_path / "out")]) == 0
    assert main(["export", str(source.backend.root), str(tmp_path / "out")]) == 1  # type: ignore[attr-defined]


def test_withdrawn_runs_are_kept_only_with_all_runs(source, tmp_path):
    with pytest.raises(ValueError, match="all_runs"):
        export(source, tmp_path / "out", include_withdrawn=True)


def test_scrub_replaces_what_redaction_does_not_know(tmp_path):
    source = Store(tmp_path / "source")
    output = outputs.energy(0).model_copy(
        update={
            "record": {
                "debug_env": {"BUILD": "/opt/builds/x", "IMAGE": "10.1.2.3:5000/a"}
            },
            "logs": "loaded /opt/builds/x/lib.so\n",
        }
    )
    source.put(ran(output, XTB))
    scrub = {"paths": r"/opt/builds/[^\s\"]*", "registry": r"\b10(?:\.\d{1,3}){3}:\d+"}
    manifest = export(source, tmp_path / "out", scrub=scrub)
    got = Store(tmp_path / "out").get(key(0))
    assert got.record["debug_env"] == {"BUILD": "<scrubbed>", "IMAGE": "<scrubbed>/a"}
    assert got.logs == "loaded <scrubbed>\n"
    assert got.input_data == output.input_data
    assert manifest["redaction"]["scrub"] == [
        {"label": "paths", "matches": 2},
        {"label": "registry", "matches": 1},
    ]
    assert "opt/builds" not in (tmp_path / "out" / "manifest.json").read_text()
    plain = export(
        source, tmp_path / "plain", redact=False, scrub={"paths": scrub["paths"]}
    )
    assert Store(tmp_path / "plain").get(key(0)).logs == "loaded <scrubbed>\n"
    assert plain["redaction"] == {
        "enabled": False,
        "scrub": [{"label": "paths", "matches": 2}],
    }


@pytest.mark.parametrize(
    ("scrub", "message"),
    [({"bad": "("}, "regular expression"), ({"Bad Label": "x"}, "label")],
)
def test_a_bad_scrub_is_refused(source, tmp_path, scrub, message):
    with pytest.raises(ValueError, match=message):
        export(source, tmp_path / "out", scrub=scrub)


def test_scrub_on_the_command_line(source, tmp_path, capsys):
    root = str(source.backend.root)  # type: ignore[attr-defined]
    out = str(tmp_path / "out")
    assert main(["export", root, out, "--scrub", "nodes=node[0-9]", "--dry-run"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["redaction"]["scrub"][0]["label"] == "nodes"
    assert "scrub nodes:" in captured.err
    assert main(["export", root, out, "--scrub", "no-label"]) == 1
    assert "LABEL=REGEX" in capsys.readouterr().err


def test_a_dry_run_prints_json_on_stdout(source, tmp_path, capsys):
    root = str(source.backend.root)  # type: ignore[attr-defined]
    assert main(["export", root, str(tmp_path / "out"), "--dry-run"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["counts"]["keys"] == 4
    assert "4 calculations" in captured.err
