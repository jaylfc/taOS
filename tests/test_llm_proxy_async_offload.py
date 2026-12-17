import threading

import pytest

from tinyagentos.llm_proxy import LLMProxy


class _RecordingKeystore:
    def __init__(self):
        self.mint_thread = None
        self.set_models_thread = None
        self.delete_thread = None
        self.lookup_thread = None

    def mint(self, agent_name, allowed):
        self.mint_thread = threading.current_thread()
        return "sk-taos-test"

    def set_models(self, key, allowed):
        self.set_models_thread = threading.current_thread()
        return True

    def delete(self, key):
        self.delete_thread = threading.current_thread()
        return True

    def lookup(self, key):
        self.lookup_thread = threading.current_thread()
        return {"agent": "alice", "allowed_models": list(allowed) if False else ["default"]}


class _RecordingBudgetStore:
    def __init__(self):
        self.set_budget_thread = None
        self.get_thread = None

    def set_budget(self, agent_name, max_budget):
        self.set_budget_thread = threading.current_thread()

    def get(self, agent):
        self.get_thread = threading.current_thread()
        return {"spend_usd": 1.0, "max_budget_usd": 5.0}


@pytest.mark.asyncio
async def test_llm_proxy_store_calls_run_off_event_loop_thread(monkeypatch):
    loop_thread = threading.current_thread()
    ks = _RecordingKeystore()
    bs = _RecordingBudgetStore()
    proxy = LLMProxy(port=4000, data_dir="/tmp")
    monkeypatch.setattr(proxy, "_keystore", lambda: ks)
    monkeypatch.setattr(proxy, "_budget_store", lambda: bs)

    token = await proxy.create_agent_key("alice", ["gpt-4o"], max_budget=5.0)
    assert token == "sk-taos-test"
    assert ks.mint_thread is not None
    assert ks.mint_thread is not loop_thread
    assert bs.set_budget_thread is not None
    assert bs.set_budget_thread is not loop_thread

    ok = await proxy.update_agent_key("sk-taos-test", ["gpt-4o"])
    assert ok is True
    assert ks.set_models_thread is not None
    assert ks.set_models_thread is not loop_thread

    ok = await proxy.delete_agent_key("sk-taos-test")
    assert ok is True
    assert ks.delete_thread is not None
    assert ks.delete_thread is not loop_thread

    usage = await proxy.get_key_usage("sk-taos-test")
    assert usage is not None
    assert usage["info"]["key_alias"] == "taos-alice"
    assert ks.lookup_thread is not None
    assert ks.lookup_thread is not loop_thread
    assert bs.get_thread is not None
    assert bs.get_thread is not loop_thread
