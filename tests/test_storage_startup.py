"""App start-up with a stored home on a drive that is not there."""
import yaml
from fastapi.testclient import TestClient

from storage_fakes import A_ID, FakeMachine


def test_start_up_builds_the_store_and_writes_nothing_under_a_missing_drive(tmp_path, monkeypatch):
    import shutil

    from tinyagentos.app import create_app

    machine = FakeMachine(tmp_path, monkeypatch)
    machine.set_home("models", A_ID, machine.mount_a)
    shutil.rmtree(machine.mount_a / "taos")
    machine.unplug(A_ID)
    data = tmp_path / "data"
    (data / "config.yaml").write_text(yaml.dump({
        "server": {"host": "127.0.0.1", "port": 6969}, "backends": [],
        "qmd": {"url": "http://localhost:7832"}, "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }))
    app = create_app(data_dir=data)
    with TestClient(app):
        store = getattr(app.state, "storage_areas", None)
        assert store is not None and store._db is not None
    assert list(machine.mount_a.iterdir()) == []
    assert store._db is None
