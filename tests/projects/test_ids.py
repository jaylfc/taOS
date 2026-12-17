import re
import pytest
from tinyagentos.projects.ids import new_id, ID_PREFIXES


def test_new_id_format():
    for prefix in ID_PREFIXES:
        value = new_id(prefix)
        assert re.fullmatch(rf"{prefix}-[a-z2-7]{{6}}", value), value


def test_new_id_unique_across_calls():
    ids = {new_id("tsk") for _ in range(200)}
    assert len(ids) == 200


def test_new_id_rejects_unknown_prefix():
    with pytest.raises(ValueError):
        new_id("bad")


def test_friendly_project_id_uses_slug_and_creation_day():
    from tinyagentos.projects.ids import friendly_project_id
    # tsk-2r3uiy: the id carries the creation DAY as DDMMYY (UTC), not yymm.
    # 1759276800 = 2025-10-01T00:00:00Z.
    assert friendly_project_id("taOS", now=1759276800) == "prj-taos-011025"


def test_friendly_project_id_empty_stem_falls_back():
    from tinyagentos.projects.ids import friendly_project_id
    import re
    result = friendly_project_id("___")
    assert re.fullmatch(r"prj-[a-z2-7]{6}", result), result
