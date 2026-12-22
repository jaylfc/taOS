"""The refusal through the real routes: adopt by name, set-home, unplug, then act."""
import types

import yaml
from fastapi.testclient import TestClient

from storage_fakes import A_ID, FakeMachine
from taos_test_csrf import bound_csrf_token
from tinyagentos.app import create_app


def test_an_unplugged_drive_is_named_and_the_store_keeps_the_model(tmp_path, monkeypatch):
    machine = FakeMachine(tmp_path, monkeypatch)
    data = tmp_path / "data"
    data.mkdir()
    (data / "config.yaml").write_text(yaml.dump({
        "server": {"host": "127.0.0.1", "port": 6969}, "backends": [],
        "qmd": {"url": "http://localhost:7832"}, "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }))
    (data / ".setup_complete").touch()
    app = create_app(data_dir=data)
    with TestClient(app, raise_server_exceptions=False) as http:
        auth = app.state.auth
        auth.setup_user("admin", "Admin", "", "adminpass")
        token = auth.create_session(user_id=auth.find_user("admin")["id"], long_lived=True)
        csrf = bound_csrf_token(app, token)
        admin = {"Cookie": f"taos_session={token}; csrf_token={csrf}", "X-CSRF-Token": csrf}

        r = http.post(f"/api/storage/areas/{A_ID}/adopt", headers=admin,
                      json={"name": "Big drive", "content": ["models", "backups"]})
        assert r.status_code == 201, r.text
        for kind in ("models", "backups"):
            r = http.put(f"/api/storage/content/{kind}", json={"area_id": A_ID}, headers=admin)
            assert r.status_code == 200, r.text
        assert r.json()["active"] is False and "not active yet" in r.json()["note"]

        manifest = types.SimpleNamespace(id="old-1b", type="model", install={"method": "download"})
        monkeypatch.setattr(app.state.registry, "get", lambda app_id: manifest)
        monkeypatch.setattr(app.state.installation_state, "is_installed", lambda app_id: True)
        forgotten = []
        monkeypatch.setattr(app.state.registry, "mark_uninstalled", forgotten.append)
        machine.unplug(A_ID)

        r = http.post("/api/store/uninstall", json={"app_id": "old-1b"}, headers=admin)
        assert r.status_code == 409, r.text
        assert "drive Big drive is not connected" in r.text
        assert not forgotten
        content = http.get("/api/storage/content", headers=admin).json()["content"]
        assert content["models"]["available"] is False
