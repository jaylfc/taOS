from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tinyagentos.fast_yaml import load_yaml

CATALOG = Path(__file__).parent.parent / "app-catalog"


def test_every_catalogue_file_reads_the_same():
    files = sorted(CATALOG.glob("**/*.yaml"))
    assert len(files) > 50
    for file in files:
        text = file.read_text()
        assert load_yaml(text) == yaml.safe_load(text), file


@pytest.mark.parametrize("text", ["!!python/object/apply:os.getcwd []", "a: [", "a: b: c"])
def test_what_safe_load_refuses_is_refused(text):
    with pytest.raises(yaml.YAMLError):
        load_yaml(text)
