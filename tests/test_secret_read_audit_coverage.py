"""Secret-read audit coverage guard (#121, audit-by-default).

Jay's blocking item 1 on PR #4881: the audit was opt-in, so most secret
reads were never logged.  ``SecretsStore.get()`` now records a row on
EVERY read that returns plaintext: callers pass an explicit ``source``
naming their subsystem, and a caller that passes nothing is recorded
under the ``internal:unspecified`` fallback rather than silently
skipped.  The gateway aggregates to one row per process per key via
``once_per_process=True``.

These tests pin that coverage so it cannot silently regress:

- runtime tests prove a bare ``get()`` is audited, the store's own
  ``update()`` read is attributed, the gateway aggregation holds, and
  representative caller classes record their own source;
- static guards enumerate every plaintext call site in
  ``tinyagentos/`` and fail if a site loses (or never gains) its
  explicit ``source``, if a call site appears that the table does not
  know about, or if a new ``_dec`` caller reaches plaintext without
  recording a read.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.secrets import SecretsStore

_PKG = Path(__file__).resolve().parent.parent / "tinyagentos"
_TARGETS = {"get", "get_agent_secrets", "get_agent_github_installations"}
_SECRET_RECEIVER = re.compile(r"(^|\.)secrets(_store)?$")


@pytest_asyncio.fixture
async def store(tmp_path):
    s = SecretsStore(tmp_path / "secrets.db")
    await s.init()
    yield s
    await s.close()


@pytest.mark.asyncio
class TestAuditByDefault:
    async def test_bare_get_is_audited_with_default_source(self, store):
        """A get() whose caller passes no source still leaves a row,
        labelled with the internal:unspecified fallback."""
        secret_id = await store.add("BARE_KEY", "v")
        await store.get("BARE_KEY")
        rows = await store.get_read_audit(secret_id)
        assert len(rows) == 1
        assert rows[0]["source"] == "internal:unspecified"

    async def test_update_read_is_attributed_internal_update(self, store):
        """SecretsStore.update() reads through get() to check the
        write_once pin; that read is attributed internal:update."""
        secret_id = await store.add("UPD_KEY", "v1")
        assert await store.get_read_audit(secret_id) == []
        await store.update("UPD_KEY", value="v2")
        rows = await store.get_read_audit(secret_id)
        assert [r["source"] for r in rows] == ["internal:update"]

    async def test_once_per_process_aggregates_per_key_and_source(self, store):
        """once_per_process=True records only the first read of a given
        secret under a given source for this store instance's lifetime;
        other keys and other sources still record."""
        a = await store.add("AGG_A", "v")
        b = await store.add("AGG_B", "v")
        for _ in range(3):
            await store.get("AGG_A", source="gateway", once_per_process=True)
        assert len(await store.get_read_audit(a)) == 1
        await store.get("AGG_B", source="gateway", once_per_process=True)
        assert len(await store.get_read_audit(b)) == 1
        # A non-aggregated read under the same source still records.
        await store.get("AGG_A", source="gateway")
        assert len(await store.get_read_audit(a)) == 2

    async def test_gateway_resolve_api_key_audits_once_per_key(self, store):
        """The gateway reads a provider key on every call; the audit
        must show one gateway row per key per process, not one per
        request."""
        from tinyagentos.llm_gateway.forward import resolve_api_key

        secret_id = await store.add("GATEWAY_KEY", "sk-test")
        state = SimpleNamespace(secrets=store)
        assert await resolve_api_key(state, "os.environ/GATEWAY_KEY") == "sk-test"
        assert await resolve_api_key(state, "os.environ/GATEWAY_KEY") == "sk-test"
        rows = await store.get_read_audit(secret_id)
        assert len(rows) == 1
        assert rows[0]["source"] == "gateway"

    async def test_runtime_presence_helpers_record_their_sources(self, store):
        """The claude/grok/kilo/hermes presence checks decrypt the key
        on every call; each leaves a row under its own source."""
        from tinyagentos import (
            claude_code_runtime,
            grok_build_runtime,
            hermes_runtime,
            kilo_runtime,
            taos_agent_cli_harnesses,
        )

        cases = [
            (claude_code_runtime.CLAUDE_CODE_TOKEN_SECRET,
             claude_code_runtime.claude_code_token_present, "claude-code"),
            (grok_build_runtime.XAI_API_KEY_SECRET,
             grok_build_runtime.grok_key_present, "grok-build"),
            (kilo_runtime.KILO_API_KEY_SECRET,
             kilo_runtime.kilo_key_present, "kilo"),
            (hermes_runtime.HERMES_API_KEY_SECRET,
             hermes_runtime.hermes_key_present, "hermes"),
        ]
        state = SimpleNamespace(secrets=store)
        for secret_name, helper, _source in cases:
            await store.add(secret_name, "v")
            assert await helper(state) is True
        # The taos-agent harness helper reads the same hermes key.
        key, problem = await taos_agent_cli_harnesses.hermes_key_or_problem(state)
        assert problem is None and key == "v"

        for secret_name, _helper, source in cases:
            rows = await store.get_read_audit(
                (await store.get(secret_name, source="internal:test"))["id"]
            )
            sources = [r["source"] for r in rows]
            assert source in sources, (secret_name, sources)
        hermes_rows = await store.get_read_audit(
            (await store.get(
                hermes_runtime.HERMES_API_KEY_SECRET, source="internal:test"
            ))["id"]
        )
        # hermes_key_present + hermes_key_or_problem: two hermes rows.
        assert [r["source"] for r in hermes_rows].count("hermes") == 2

    async def test_github_installations_accept_explicit_source(self, store):
        """github_token.py passes source="github-token" so installation
        reads are no longer mislabelled as agent reads."""
        import json

        secret_id = await store.add(
            "gh-install",
            json.dumps({"installation_id": 1, "repo_full_name": "a/b"}),
            category="github-installation",
            agents=["agent-a"],
        )
        await store.get_agent_github_installations(
            "agent-a", source="github-token"
        )
        rows = await store.get_read_audit(secret_id)
        assert [r["source"] for r in rows] == ["github-token"]


def _call_sites():
    """Yield (relpath, receiver, method, node) for every call in
    tinyagentos/ whose method is a SecretsStore plaintext reader."""
    for path in sorted(_PKG.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text("utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _TARGETS
            ):
                yield (
                    str(path.relative_to(_PKG)),
                    ast.unparse(node.func.value),
                    node.func.attr,
                    node,
                )


# Every SecretsStore plaintext call site in tinyagentos/, by file:
# (receiver source text, method) -> number of call sites.  A new site
# in a listed file, or a site anywhere whose receiver names the
# secrets store, fails the guard until it is added here WITH an
# explicit source at the call site.
_EXPECTED_SITES = {
    "secrets.py": {("self", "get"): 1},
    "app.py": {("secrets_store", "get"): 1},
    "backup_export.py": {("secrets", "get"): 1},
    "claude_code_runtime.py": {("store", "get"): 1},
    "deployer.py": {("req.secrets_store", "get_agent_secrets"): 1},
    "github_token.py": {("secrets_store", "get_agent_github_installations"): 1},
    "grok_build_runtime.py": {("store", "get"): 2},
    "hermes_runtime.py": {("store", "get"): 1},
    "kilo_runtime.py": {("store", "get"): 2},
    "taos_agent_cli_harnesses.py": {("store", "get"): 1},
    "taos_agent_runtime.py": {("store", "get"): 1},
    "gpu_broker/service.py": {("app.state.secrets", "get"): 2},
    "grok_build_agent/secret_rotation.py": {("store", "get_agent_secrets"): 1},
    "llm_gateway/forward.py": {("store", "get"): 1},
    "routes/auth_broker.py": {("secrets_store", "get"): 1},
    "routes/broker.py": {("request.app.state.secrets", "get"): 2},
    "routes/channel_hub.py": {("secrets_store", "get"): 1},
    "routes/github.py": {("secrets_store", "get"): 1, ("secrets", "get"): 1},
    "routes/github_oauth.py": {("secrets", "get"): 1},
    "routes/library.py": {("secrets", "get"): 1},
    "routes/mail.py": {("secrets", "get"): 1},
    "routes/mcp.py": {("secrets_store", "get"): 1},
    "routes/providers.py": {("secrets_store", "get"): 1, ("secrets", "get"): 1},
    "routes/reddit.py": {("secrets", "get"): 1},
    "routes/secrets.py": {
        ("store", "get"): 4,
        ("store", "get_agent_secrets"): 2,
        ("store", "get_agent_github_installations"): 1,
    },
    "routes/system_logs.py": {("store", "get"): 1},
}


def _is_store_site(relpath, receiver, method):
    if (receiver, method) in _EXPECTED_SITES.get(relpath, {}):
        return True
    return bool(_SECRET_RECEIVER.search(receiver))


class TestCallSiteGuard:
    def test_every_store_call_site_passes_an_explicit_source(self):
        counted: dict[str, dict[tuple[str, str], int]] = {}
        for relpath, receiver, method, node in _call_sites():
            if not _is_store_site(relpath, receiver, method):
                continue
            counted.setdefault(relpath, {}).setdefault((receiver, method), 0)
            counted[relpath][(receiver, method)] += 1
            kw = {k.arg: k.value for k in node.keywords}
            assert "source" in kw, (
                f"{relpath}:{node.lineno}: {receiver}.{method}() reaches "
                "plaintext without an explicit source"
            )
            value = kw["source"]
            assert isinstance(value, ast.Constant) and isinstance(value.value, str) \
                and value.value, (
                    f"{relpath}:{node.lineno}: source must be a non-empty "
                    "string literal"
                )
        assert counted == _EXPECTED_SITES, (
            "SecretsStore call-site table drifted: "
            f"counted={counted} expected={_EXPECTED_SITES}"
        )

    def test_every_dec_caller_records_a_read(self):
        """Any SecretsStore method that decrypts via _dec must also
        record the read in the same method, via _record_read or via
        _audit_read (the source-policy wrapper around it)."""
        tree = ast.parse((_PKG / "secrets.py").read_text("utf-8"))
        decrypting = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                calls = {
                    n.func.attr
                    for n in ast.walk(node)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                }
                if "_dec" in calls:
                    decrypting[node.name] = calls
        assert set(decrypting) == {
            "get",
            "get_agent_secrets",
            "get_agent_github_installations",
        }
        for name, calls in decrypting.items():
            assert "_record_read" in calls or "_audit_read" in calls, (
                f"SecretsStore.{name} decrypts without recording a read"
            )

    def test_no_dec_callers_outside_the_store(self):
        """_dec is the store's private decrypt seam; nothing outside
        secrets.py may reach plaintext through it."""
        offenders = []
        for path in sorted(_PKG.rglob("*.py")):
            if "__pycache__" in path.parts or path.name == "secrets.py":
                continue
            tree = ast.parse(path.read_text("utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "_dec"
                ):
                    offenders.append(f"{path.relative_to(_PKG)}:{node.lineno}")
        assert offenders == []
