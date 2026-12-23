"""An unplugged drive: every writer refuses, reads keep working, nothing is lost.

All drives are simulated (see storage_fakes): no real drive is touched.
"""
import asyncio
import types

import pytest

from storage_fakes import A_ID, B_ID, FakeMachine, files_under, write_archive
from tinyagentos.cluster import model_archive

NOT_CONNECTED = "is not connected"


@pytest.fixture
def machine(tmp_path, monkeypatch):
    return FakeMachine(tmp_path, monkeypatch)


def _unplug_models_home(machine):
    """Models home on drive A, then drive A is pulled: the mount point stays, empty."""
    import shutil

    machine.set_home("models", A_ID, machine.mount_a, seed=machine.default_models)
    shutil.rmtree(machine.mount_a / "taos")
    machine.unplug(A_ID)


def test_worker_join_does_not_move_the_only_copy_off_a_missing_drive(machine, monkeypatch):
    from tinyagentos.cluster.manager import ClusterManager
    from tinyagentos.cluster.worker_protocol import WorkerInfo

    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    _unplug_models_home(machine)

    async def join():
        manager = ClusterManager()
        ok, _ = await manager.register_worker(
            WorkerInfo(name="box", url="http://box.invalid", hardware={"ram_mb": 64000}))
        assert ok
        await asyncio.gather(*manager._background_tasks)

    asyncio.run(join())
    assert files_under(archive) == ["example-4b.json", "example-4b/m.gguf"]
    assert files_under(machine.mount_a) == []


def test_worker_join_says_which_drive_is_missing(machine, monkeypatch):
    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    _unplug_models_home(machine)
    events = []

    class Notes:
        async def emit_event(self, *args, **kwargs):
            events.append(args)

    asyncio.run(model_archive.promote_compatible_models({}, "box", notifications=Notes()))
    assert any(NOT_CONNECTED in body for _, _, body in events), events


def test_promote_route_reports_the_refusal(machine, monkeypatch):
    from tinyagentos.routes.cluster import promote_archived_models

    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    _unplug_models_home(machine)
    worker = types.SimpleNamespace(name="box", status="online", hardware={})
    state = types.SimpleNamespace(
        cluster_manager=types.SimpleNamespace(get_workers=lambda: [worker]))
    got = asyncio.run(promote_archived_models(
        types.SimpleNamespace(app=types.SimpleNamespace(state=state))))
    assert got["promoted"] == 0
    assert NOT_CONNECTED in got["refused"]["example-4b"]


def test_promote_does_not_move_from_a_missing_archive_drive(machine):
    """A stale copy left under the empty mount point is not moved either."""
    home = machine.set_home("model-archive", A_ID, machine.mount_a)
    write_archive(home)
    machine.unplug(A_ID)
    asyncio.run(model_archive.promote_compatible_models({}, "box"))
    assert files_under(home) == ["example-4b.json", "example-4b/m.gguf"]
    assert files_under(machine.default_models) == []


def test_another_drive_at_the_same_path_is_refused(machine, monkeypatch):
    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    machine.set_home("models", A_ID, machine.mount_a)
    machine.unplug(A_ID)
    machine.unplug(B_ID)
    machine.plug(B_ID, "sdc1", machine.mount_a)
    asyncio.run(model_archive.promote_compatible_models({}, "box"))
    assert files_under(archive) == ["example-4b.json", "example-4b/m.gguf"]


def test_connected_drive_still_promotes(machine, monkeypatch):
    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    home = machine.set_home("models", A_ID, machine.mount_a)
    assert asyncio.run(model_archive.promote_compatible_models({}, "box")) == ["example-4b"]
    assert (home / "llama-cpp" / "example" / "example-4b" / "m.gguf").read_text() == "only-copy"
    # Promotion copies; the archive copy stays until a person asks for it to be removed.
    assert files_under(archive) == ["example-4b.json", "example-4b/m.gguf"]


# -- installers ----------------------------------------------------------------

VARIANT = {"id": "q4", "format": "gguf", "download_url": "https://example.invalid/new.gguf"}


def _fake_download(module, monkeypatch, fetched):
    async def fake(url, dest, **kw):
        fetched.append(dest)
        dest.write_text("new")
        return dest

    monkeypatch.setattr(module, "download_file", fake)


def test_download_install_refuses_and_cached_reads_still_work(machine, monkeypatch):
    from tinyagentos.installers import download_installer as di

    fetched = []
    _fake_download(di, monkeypatch, fetched)
    held = machine.default_models / "llama-cpp" / "old" / "old-1b"
    held.mkdir(parents=True)
    (held / "new.gguf").write_text("x")
    _unplug_models_home(machine)
    inst = di.DownloadInstaller()
    refused = asyncio.run(inst.install("fresh-1b", {"backend": "llama-cpp"}, variant=VARIANT))
    assert refused["success"] is False and NOT_CONNECTED in refused["error"]
    assert not fetched and not (machine.mount_a / "taos").exists()
    cached = asyncio.run(inst.install("old-1b", {"backend": "llama-cpp"}, variant=VARIANT))
    assert cached["success"] and cached["cached"]


def test_hf_multi_install_refuses(machine, monkeypatch):
    from tinyagentos.installers import hf_multi_installer as hf

    async def listing(*a, **k):
        return [{"rfilename": "w.bin", "size": 3}]

    fetched = []
    _fake_download(hf, monkeypatch, fetched)
    monkeypatch.setattr(hf, "list_hf_repo_files", listing)
    _unplug_models_home(machine)
    got = asyncio.run(hf.HFMultiInstaller().install("fresh-1b", {}, variant={"hf_repo": "o/r"}))
    assert got["success"] is False and NOT_CONNECTED in got["error"]
    assert not fetched and not (machine.mount_a / "taos").exists()


def _rkllama(machine, monkeypatch):
    from tinyagentos.installers.rkllamacpp_installer import RkLlamaCppInstaller

    install_dir = machine.tmp / "svc"
    (install_dir / "bin").mkdir(parents=True)
    (install_dir / "bin" / "llama-server").write_text("")
    inst = RkLlamaCppInstaller(install_dir=install_dir, port=30999)
    fetched = []

    async def download(url, dest, sha):
        fetched.append(dest)
        dest.write_text("new")

    async def ok(*a, **k):
        return True

    monkeypatch.setattr(inst, "_download", download)
    monkeypatch.setattr(inst, "_systemctl", ok)
    monkeypatch.setattr(inst, "_wait_for_server", ok)
    return inst, fetched


def test_rkllamacpp_install_refuses(machine, monkeypatch):
    inst, fetched = _rkllama(machine, monkeypatch)
    _unplug_models_home(machine)
    got = asyncio.run(inst.install("fresh-1b", {}, variant=VARIANT))
    assert got["success"] is False and NOT_CONNECTED in got["error"]
    assert not fetched and not (machine.mount_a / "taos").exists()


def test_mlx_install_and_uninstall_refuse(machine, monkeypatch):
    from tinyagentos.installers import mlx_installer as mlx

    ran = []

    async def runtime(self):
        ran.append("runtime")
        return True, ""

    from tinyagentos.installers import download_installer as di

    _fake_download(di, monkeypatch, ran)
    monkeypatch.setattr(mlx, "is_apple_silicon", lambda: True)
    monkeypatch.setattr(mlx.MLXInstaller, "_ensure_mlx_lm", runtime)
    _unplug_models_home(machine)
    inst = mlx.MLXInstaller()
    got = asyncio.run(inst.install("fresh-1b", {}, variant=VARIANT))
    assert got["success"] is False and NOT_CONNECTED in got["error"]
    assert not ran and not (machine.mount_a / "taos").exists()
    gone = asyncio.run(inst.uninstall("fresh-1b"))
    assert gone["success"] is False and NOT_CONNECTED in gone["error"]


@pytest.mark.parametrize("kind", ["download", "hf_multi", "rkllamacpp"])
def test_uninstall_refuses_while_a_models_drive_is_missing(machine, monkeypatch, kind):
    """Saying 'uninstalled' while the files sit on the unplugged drive would be wrong."""
    from tinyagentos.installers.download_installer import DownloadInstaller
    from tinyagentos.installers.hf_multi_installer import HFMultiInstaller

    held = machine.default_models / "rk-llama.cpp" / "old" / "old-1b"
    held.mkdir(parents=True)
    (held / "m.gguf").write_text("x")
    _unplug_models_home(machine)
    inst = {"download": DownloadInstaller, "hf_multi": HFMultiInstaller,
            "rkllamacpp": lambda: _rkllama(machine, monkeypatch)[0]}[kind]()
    got = asyncio.run(inst.uninstall("old-1b"))
    assert got["success"] is False and NOT_CONNECTED in got["error"], got
    assert (held / "m.gguf").exists()


def test_mlx_uninstall_finds_the_manifest_on_an_older_root(machine, monkeypatch):
    """Uninstall must search the older roots too (home-first read sites do):
    a manifest installed before the home moved cannot be answered with
    success and 0 files deleted while it still sits on an older root."""
    from tinyagentos.installers import mlx_installer as mlx

    home = machine.set_home("models", A_ID, machine.mount_a,
                            seed=machine.default_models)
    older = machine.default_models / "mlx" / "fresh" / "fresh-1b"
    older.mkdir(parents=True)
    (older / "m.safetensors").write_text("x")
    inst = mlx.MLXInstaller()
    got = asyncio.run(inst.uninstall("fresh-1b"))
    assert got["success"] is True, got
    assert got["deleted"] == 1, got
    assert not older.exists()


# -- LoRA Studio ---------------------------------------------------------------

def _lora_row(**kw):
    return {"id": "lora-x", "source_url": "https://civitai.invalid/models/1",
            "civitai_model_id": 1, "civitai_version_id": None, "file_path": "", **kw}


class _Store:
    def __init__(self, row):
        self.row, self.deleted = row, False

    async def get(self, lora_id):
        return self.row

    async def update(self, lora_id, **kw):
        self.row.update(kw)

    async def delete(self, lora_id):
        self.deleted = True


def test_lora_ingest_refuses(machine, monkeypatch):
    from tinyagentos.routes import lora_studio

    fetched = []

    async def fetch_model(*a):
        return {"type": "LORA", "modelVersions": [{"id": 1, "files": [
            {"name": "x.safetensors", "downloadUrl": "https://example.invalid/x"}]}]}

    _fake_download(lora_studio, monkeypatch, fetched)
    monkeypatch.setattr(lora_studio, "_fetch_model", fetch_model)
    _unplug_models_home(machine)
    store = _Store(_lora_row())
    with pytest.raises(lora_studio.CivitaiIngestError, match=NOT_CONNECTED):
        asyncio.run(lora_studio.run_civitai_ingest(store, "lora-x", ""))
    assert store.row["status"] == "failed" and not fetched
    assert not (machine.mount_a / "taos").exists()


def _delete_lora(store):
    from tinyagentos.routes import lora_studio

    request = types.SimpleNamespace(app=types.SimpleNamespace(
        state=types.SimpleNamespace(lora_store=store)))
    return asyncio.run(lora_studio.delete_lora(request, "lora-x"))


def test_lora_delete_on_a_missing_drive_keeps_the_row(machine):
    home = machine.set_home("models", A_ID, machine.mount_a)
    lora = home / "loras" / "x" / "x.safetensors"
    lora.parent.mkdir(parents=True)
    lora.write_text("w")
    machine.unplug(A_ID)
    store = _Store(_lora_row(file_path=str(lora)))
    got = _delete_lora(store)
    assert got.status_code == 409 and NOT_CONNECTED in got.body.decode()
    assert not store.deleted and lora.exists()


def test_lora_on_an_older_root_is_found_after_the_home_has_its_own_folder(machine):
    old = machine.default_models / "loras" / "x" / "x.safetensors"
    old.parent.mkdir(parents=True)
    old.write_text("w")
    home = machine.set_home("models", A_ID, machine.mount_a, seed=machine.default_models)
    (home / "loras").mkdir()
    store = _Store(_lora_row(file_path=str(old)))
    got = _delete_lora(store)
    assert store.deleted and not old.parent.exists(), getattr(got, "body", got)
