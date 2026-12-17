import sqlite3
from unittest.mock import patch

import pytest

from tinyagentos.user_personas import UserPersonaStore


class _CountingConnection(sqlite3.Connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.close_count = 0

    def close(self):
        self.close_count += 1
        super().close()


class TestUserPersonaStoreConnectionClose:
    @pytest.fixture
    def store(self, tmp_path):
        return UserPersonaStore(tmp_path / "personas.db")

    def _opened_by(self, store, op):
        real_connect = sqlite3.connect
        created = []

        def spy_connect(database, *args, **kwargs):
            kwargs["factory"] = _CountingConnection
            con = real_connect(database, *args, **kwargs)
            created.append(con)
            return con

        with patch("tinyagentos.user_personas.sqlite3.connect", side_effect=spy_connect):
            op(store)
        assert len(created) == 1, f"expected exactly one connection, got {len(created)}"
        return created[0]

    def test_create_closes_connection(self, store):
        store.init()
        con = self._opened_by(
            store,
            lambda s: s.create(name="N", soul_md="S", agent_md="A", description="d"),
        )
        assert con.close_count == 1

    def test_get_closes_connection(self, store):
        store.init()
        pid = store.create(name="N", soul_md="S")
        con = self._opened_by(store, lambda s: s.get(pid))
        assert con.close_count == 1
        assert store.get(pid) is not None

    def test_update_closes_connection(self, store):
        store.init()
        pid = store.create(name="N", soul_md="S")
        con = self._opened_by(store, lambda s: s.update(pid, soul_md="new"))
        assert con.close_count == 1
        assert store.get(pid)["soul_md"] == "new"

    def test_delete_closes_connection(self, store):
        store.init()
        pid = store.create(name="N", soul_md="S")
        con = self._opened_by(store, lambda s: s.delete(pid))
        assert con.close_count == 1
        assert store.get(pid) is None

    def test_list_closes_connection(self, store):
        store.init()
        store.create(name="A", soul_md="S")
        store.create(name="B", soul_md="S")
        con = self._opened_by(store, lambda s: s.list())
        assert con.close_count == 1
        assert len(store.list()) == 2
