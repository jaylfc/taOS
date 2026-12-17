import yaml
from pathlib import Path

import pytest

from tinyagentos.app import create_app
from tinyagentos.base_store import open_stores


def _make_data_dir(tmp_path):
    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    return tmp_path


@pytest.mark.asyncio
async def test_no_open_stores_after_lifespan(tmp_path):
    app = create_app(data_dir=_make_data_dir(tmp_path))
    async with app.router.lifespan_context(app):
        pass
    remaining = [s for s in open_stores() if getattr(s, "_db", None) is not None]
    assert remaining == [], [type(s).__name__ for s in remaining]
    assert open_stores() == [], [type(s).__name__ for s in open_stores()]
