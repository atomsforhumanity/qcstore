import json
from pathlib import Path

import pytest

from qcstore import HttpBackend, Store, export, verify
from tests import outputs
from tests.http_server import serve
from tests.outputs import XTB, ran, unmarked


@pytest.fixture(autouse=True)
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("QCSTORE_CACHE", str(tmp_path / "cache"))
    return tmp_path / "cache"


@pytest.fixture
def exported(tmp_path: Path) -> Path:
    source = Store(tmp_path / "source")
    source.put(ran(outputs.energy(0), XTB), tags=["screen"])
    source.put(ran(outputs.energy(1), {"xtb": "6.8.0"}), tags=["screen"])
    source.put(ran(outputs.optimization(), {"qcopt": "3"}), tags=["screen"])
    source.put(ran(outputs.hessian(), XTB))
    source.put(ran(outputs.files_output(), {"files": "1"}), tags=["screen"])
    export(source, tmp_path / "site" / "D0001" / "v1" / "store", all_tags=True)
    return tmp_path / "site"


def url_of(base: str) -> str:
    return base + "D0001/v1/store/"


def test_a_published_store_reads_as_its_local_copy(exported):
    local = Store(exported / "D0001" / "v1" / "store")
    with serve(exported) as (base, _):
        remote = Store(url_of(base))
        assert isinstance(remote.backend, HttpBackend) and remote.read_only
        assert sorted(remote.iter()) == sorted(local.iter())
        for key in local.iter():
            assert unmarked(remote.get(key)) == unmarked(local.get(key))
            assert remote.runs(key) == local.runs(key)
        opt = local.key(outputs.optimization().input_data)
        assert remote.blob(opt, "logs") == b"converged in 3 steps\n"
        assert remote.blob(opt, "results.files.binary/state.npz") == b"PK\x03"


def test_the_index_comes_with_the_export(exported, cache):
    with serve(exported) as (base, requests):
        index = Store(url_of(base)).index()
        assert len(index.query(tag="screen")) == 4
        assert index.path.parent.parent == cache / "exports"
        assert sum("index.sqlite" in r for r in requests) == 1
        Store(url_of(base)).index()
        assert sum("index.sqlite" in r for r in requests) == 1  # cached


def test_verify_checks_a_published_export(exported):
    with serve(exported) as (base, _):
        report = verify(Store(url_of(base)))
    assert report.problems == [] and report.keys == 5


def test_a_published_store_is_read_only(exported):
    with serve(exported) as (base, _):
        remote = Store(url_of(base))
        with pytest.raises(PermissionError):
            remote.put(ran(outputs.energy(9), XTB))
        with pytest.raises(PermissionError, match="read-only"):
            remote.backend.put("x", b"")


def test_directories_exist_by_their_parents_listing(exported):
    with serve(exported) as (base, _):
        backend = HttpBackend(url_of(base), cache=False)
        assert backend.exists("records") and backend.exists("records/k1")
        assert not backend.exists("records/k9")
        assert backend.list("records") == ["k1"]
        assert backend.list("nowhere") == []


def test_files_are_fetched_once_with_a_cache(exported):
    with serve(exported) as (base, requests):
        key = next(Store(url_of(base)).iter())
        Store(url_of(base)).get(key)
        before = len(requests)
        Store(url_of(base)).get(key)
        assert requests[before:] == ["/D0001/v1/store/manifest.json"]


def test_without_a_cache_journals_are_read_by_range(exported, monkeypatch):
    monkeypatch.setenv("QCSTORE_CACHE", "0")
    with serve(exported) as (base, _):
        backend = HttpBackend(url_of(base))
        assert backend.cache_dir is None
        path = "journals/export/journal.jsonl"
        whole = backend.get(path)
        assert backend.get(path, 10) == whole[10:]
        assert backend.get(path, len(whole)) == b""  # 416


def test_a_server_that_ignores_range(exported):
    with serve(exported, ranges=False) as (base, _):
        backend = HttpBackend(url_of(base), cache=False)
        path = "journals/export/journal.jsonl"
        assert backend.get(path, 5) == backend.get(path)[5:]


def test_a_changed_file_is_refused(exported):
    blob = next((exported / "D0001").rglob("output.logs"))
    blob.write_text("tampered")
    with serve(exported) as (base, _):
        remote = Store(url_of(base))
        with pytest.raises(ValueError, match="listing"):
            for key in remote.iter():
                remote.get(key)
        assert verify(Store(url_of(base))).problems


def test_a_url_that_is_not_an_export(tmp_path):
    with serve(tmp_path) as (base, _):
        with pytest.raises(FileNotFoundError, match="not a qcstore export"):
            list(Store(base).iter())


def test_copy_a_published_selection_into_a_store_of_your_own(exported, tmp_path):
    mine = Store(tmp_path / "mine")
    with serve(exported) as (base, _):
        remote = Store(url_of(base))
        keys = [row["key"] for row in remote.index().query(tag="screen")]
        assert remote.copy_to(mine, keys) == 4
    assert verify(mine).problems == []
    assert not mine.read_only


def test_the_manifest_is_served_beside_the_store(exported):
    with serve(exported) as (base, _):
        manifest = HttpBackend(url_of(base), cache=False).manifest
    on_disk = json.loads((exported / "D0001/v1/store/manifest.json").read_text())
    assert manifest == on_disk


def test_absent_directories_cost_no_requests(exported):
    with serve(exported) as (base, requests):
        remote = Store(url_of(base))
        keys = list(remote.iter())
        for key in keys:
            remote.runs(key)
        before = len(requests)
        for key in keys:
            remote.runs(key)  # listings are in memory now: no request at all
        assert len(requests) == before
        assert not any("carries/.listing" in r for r in requests)


def test_a_cold_read_of_one_key_skips_the_listings_above_it(exported, tmp_path):
    key = next(Store(exported / "D0001" / "v1" / "store").iter())
    with serve(exported) as (base, requests):
        backend = HttpBackend(url_of(base), cache=False)
        Store(backend).get(key)
    assert not any(r.endswith(f"/records/k1/{key[3:5]}/.listing") for r in requests)
    # the key's listing, its pointer, the run's listing, the record: then its blobs
    assert len([r for r in requests if "/blobs/" not in r]) == 4
