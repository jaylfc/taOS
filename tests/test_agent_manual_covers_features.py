"""Doc-coverage guard for the 12-08 doc-drift audit (tsk-eqypp2).

The lead audit found 28 code PRs merged since 12-04, 16 with no doc/skill/manual
change. These five shipped features had NO user or agent guidance. This test pins
that each feature is now described in its required doc target, with the exact
endpoint/flag/kind tokens a reader would need.

Every token asserted here was verified to exist on origin/dev at write time
(grep the cited source file); the skills-audit rule is that every endpoint, path
and flag cited in a doc must exist on the base branch, and this test is the
doc-side half of that contract.
"""

import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

# Feature -> (doc file, required substrings).
#
# Compiled-manual budget note: docs/taos-agent-manual.md is at its 18500-char
# compile limit (tests/test_agent_manual_compiled.py), so new agent-manual
# content lives in NON-compiled docs/agent-manual/ files (the mobile/ precedent)
# or in the skill / agent-coordination doc, never in the compiled manual.

# 1. Chat content blocks (#4502, renderer registry): kinds, JSON shape, safety.
CONTENT_BLOCKS = (
    "docs/agent-manual/repo/15-content-blocks.md",
    [
        "content_blocks",
        "renderer registry",
        "unsupported block",
        "text",
        "code",
        "diff",
        "table",
        "image",
        "file",
    ],
)

# 2. Projects board paging (#4653/#4674): limit, before cursor, updated_since,
#    /tasks/counts, and the slug-vs-id note.
BOARD_PAGING = (
    ".claude/skills/taos-agent/SKILL.md",
    [
        "/api/projects/{project_id}/tasks",
        "limit",
        "before",
        "updated_since",
        "/api/projects/{project_id}/tasks/counts",
        "slug",
    ],
)

# 3. Kilo agents (#4702..#4747): deploy, kilo auth login, bridge DM, bus-approval
#    gate, troubleshooting.
KILO_AGENTS = (
    "docs/agent-manual/repo/16-kilo-agents.md",
    [
        "Deploy a Kilo agent",
        "kilo auth login",
        "taos-kilo-bridge",
        "journal",
        "bus-approval",
    ],
)

# 3b. Grok Build agents: deploy, one-time `grok login`, optional xAI key,
#     bridge DM, bus-approval gate, troubleshooting.
GROK_BUILD_AGENTS = (
    "docs/agent-manual/repo/17-grok-build-agents.md",
    [
        "Deploy a Grok Build agent",
        "grok login --device-auth",
        "XAI_API_KEY",
        "taos-grok-build-bridge",
        "journal",
        "bus-approval",
    ],
)

# 4. Human bus assertions (#4732): from=human:<uid>, 600 s, bus-id binding, 503.
HUMAN_ASSERTIONS = (
    "docs/agent-coordination.md",
    [
        "human:<user_id>",
        "600",
        "TAOS_A2A_BUS_ID",
        "503",
    ],
)

# 5. verified_team_member exception for the taos- prefix (#4691).
VERIFIED_TEAM_MEMBER = (
    "docs/agent-coordination.md",
    [
        "verified_team_member",
        "taos-",
    ],
)

FEATURES = [
    ("content-blocks", CONTENT_BLOCKS),
    ("board-paging", BOARD_PAGING),
    ("kilo-agents", KILO_AGENTS),
    ("grok-build-agents", GROK_BUILD_AGENTS),
    ("human-assertions", HUMAN_ASSERTIONS),
    ("verified-team-member", VERIFIED_TEAM_MEMBER),
]


def _read(rel: str) -> str:
    path = REPO_ROOT / rel
    assert path.exists(), f"doc target missing: {rel}"
    return path.read_text(encoding="utf-8")


def test_content_blocks_documented():
    rel, tokens = CONTENT_BLOCKS
    content = _read(rel)
    missing = [t for t in tokens if t not in content]
    assert not missing, f"{rel} missing content-block tokens: {missing}"


def test_board_paging_documented():
    rel, tokens = BOARD_PAGING
    content = _read(rel)
    missing = [t for t in tokens if t not in content]
    assert not missing, f"{rel} missing board-paging tokens: {missing}"


def test_kilo_agents_documented():
    rel, tokens = KILO_AGENTS
    content = _read(rel)
    missing = [t for t in tokens if t not in content]
    assert not missing, f"{rel} missing kilo-agent tokens: {missing}"


def test_grok_build_agents_documented():
    rel, tokens = GROK_BUILD_AGENTS
    content = _read(rel)
    missing = [t for t in tokens if t not in content]
    assert not missing, f"{rel} missing grok-build-agent tokens: {missing}"


def test_human_assertions_documented():
    rel, tokens = HUMAN_ASSERTIONS
    content = _read(rel)
    missing = [t for t in tokens if t not in content]
    assert not missing, f"{rel} missing human-assertion tokens: {missing}"


def test_verified_team_member_documented():
    rel, tokens = VERIFIED_TEAM_MEMBER
    content = _read(rel)
    missing = [t for t in tokens if t not in content]
    assert not missing, f"{rel} missing verified-team-member tokens: {missing}"
