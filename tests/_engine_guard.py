"""No test fetches the taOS Agent's engine from the internet (used by conftest.py)."""
from unittest.mock import patch

import pytest


@pytest.fixture(autouse=True)
def _forbid_engine_download():
    """No test fetches the taOS Agent's engine; the engine's own tests put a stand-in here."""
    async def refuse(*_args, **_kwargs):
        raise RuntimeError("a test tried to download the taOS Agent's engine")

    from tinyagentos import opencode_engine
    with patch.object(opencode_engine, "download_file", refuse):
        yield
    opencode_engine._reset_state_for_tests()
