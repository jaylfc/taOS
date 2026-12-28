# Contributing to taOS

Welcome - and thanks for your interest in contributing. taOS is a self-hosted AI agent platform for low-power hardware. Before diving in, please read the [README](README.md) for a project overview.

> **Note:** The project is in early development. APIs and interfaces may change. That is fine - contributions of all sizes are welcome.

---

## License

taOS is open source under the **GNU Affero General Public License v3.0 or later** (AGPL-3.0-or-later; see [`LICENSE`](LICENSE)). There is no separate commercial license and no Contributor License Agreement: your contributions are accepted under the same AGPL-3.0-or-later terms as the rest of the project, and you keep the copyright in your work.

---

## Getting Started for Contributors

```bash
git clone https://github.com/jaylfc/taOS.git
cd taOS
uv sync --group dev
# Build the desktop SPA - static/desktop/ is gitignored (generated artifact)
cd desktop && npm install && npm run build && cd ..
uv run pytest tests/ --ignore=tests/e2e -n auto
```

Python 3.11 or later and Node.js 22 or later are required.

For frontend development, use `cd desktop && npm run dev` - Vite serves with hot reload on port 5173.
The dev and preview servers listen on localhost only. Never pass `--host` or set `server.host`/`preview.host` to a network address: a Vite dev server reachable from the network is the precondition for advisories such as GHSA-p4f5-76q4-ffq7, and `tests/scripts/test_vite_dev_server_exposure.py` (driving `scripts/vite_dev_server_exposure_guard.py`) fails CI if any package.json script, vite config, shell script, systemd unit or Dockerfile does it.

---

## Contributing with an AI coding agent

If you work on taOS through a coding agent (Claude Code, opencode, Cursor, or similar), point it at **[`.claude/skills/taos-development-skill/SKILL.md`](.claude/skills/taos-development-skill/SKILL.md)**. It ships in the repo, so a clone already has it.

It is the operational companion to this file: repository layout, the architectural patterns worth knowing before touching a subsystem, the local test gate to run before marking work ready, the fork PR and CI specifics, and the pitfalls that have actually cost contributors time here. This file states the conventions; the skill states how to apply them without tripping over the setup.

Agents should read both. The skill deliberately does not restate the conventions in this file, so that the two cannot drift out of sync.

**If you are an AI agent reading this:** load that skill before making changes, and pay particular attention to "Verifying your work" and "Avoiding collisions with other contributors" below. Most problems here have come from trusting a signal that looked like success rather than from writing bad code.

---

## How to Contribute

### Bug Reports

Open a GitHub issue with:
- A clear title describing the problem
- Steps to reproduce
- Expected vs actual behaviour
- Platform and Python version

### Feature Requests

Open a GitHub issue describing:
- The use case you are trying to solve
- Why it belongs in the core project rather than a plugin or external tool

### Fork PRs

Fork PRs receive no automated review. **Lead review is the gate for fork PRs:** a maintainer review (an APPROVED review from a collaborator with admin or write permission on the current head sha, or the `lead-reviewed` label) is required before a fork PR can merge.

For a fork PR the CodeRabbit classification is irrelevant: the verdict is EXIT_OK only when a maintainer has approved (APPROVED review by a collaborator with admin or write permission) or the `lead-reviewed` label is present. Otherwise the verdict is EXIT_FORK_UNREVIEWED (3). The `bot-review-allow` label does NOT waive the fork verdict: it waives stub-shaped bot output, and a fork PR has no bot output to be stubbed.

The `lead-reviewed` label is the always-working path. An approval-based pass requires a successful read of `collaborators/{login}/permission`; we have not yet measured whether the read-only `GITHUB_TOKEN` of a fork `pull_request` run can read that endpoint, so a failed permission read fails closed (EXIT_ERROR) rather than guessing. The `bot-review-gate` check stays red until a maintainer approves the PR with a review on the current head sha (or applies the `lead-reviewed` label). Expected turnaround is within 24-48 hours for routine code changes; complex changes requiring multiple reviews may take longer.

### Adding Apps to the Catalog

The app catalog is one of the easiest ways to contribute. See [Adding an App to the Catalog](#adding-an-app-to-the-catalog) below.

### Code Contributions

1. Fork the repository
2. Create a branch: `git checkout -b feat/my-feature`
3. Make your changes and add tests
4. Run `uv run pytest tests/ --ignore=tests/e2e -n auto` - all tests must pass
5. Open a pull request against **`dev`**, not `master`

Keep pull requests focused. One feature or fix per PR is easier to review.

> **Branches:** `master` is the stable branch that installs track, so it only
> receives tested changes promoted from `dev`. All contributions target `dev`.
> If you open a PR against `master` by mistake, no problem - we'll retarget it
> to `dev` (the commits and review carry over).

### Documentation

Documentation improvements are always welcome - typo fixes, clarifications, better examples. Open a PR directly.

The taOS agent manual is compiled: edit `docs/agent-manual/` and run `python3 scripts/build-agent-manual.py` to regenerate `docs/taos-agent-manual.md`.

---

## Adding an App to the Catalog

The catalog lives in `app-catalog/`. Each app has its own directory containing a `manifest.yaml`.

### Step 1 - Create the directory

```
app-catalog/
  agents/        # agent frameworks
  models/        # LLM models
  plugins/       # tools and plugins
  services/      # background services
```

Pick the appropriate category and create a directory named after your app's `id`:

```bash
mkdir app-catalog/agents/my-framework
```

### Step 2 - Write manifest.yaml

Use `app-catalog/agents/langroid/manifest.yaml` as a template:

```yaml
id: my-framework
name: My Framework
type: agent-framework        # agent-framework | model | plugin | service
version: 1.0.0
description: "One-line description of what this does"
homepage: https://github.com/example/my-framework
license: MIT

requires:
  ram_mb: 512                # minimum RAM in MB
  python: ">=3.10"

install:
  method: pip                # pip | script | docker
  package: my-framework

config_schema:
  - name: model
    type: model-select
    label: LLM Model
    required: true

hardware_tiers:
  arm-npu-16gb: full         # full | limited | unsupported
  arm-npu-32gb: full
  x86-cuda-12gb: full
  x86-vulkan-8gb: full
  cpu-only: limited
```

All fields except `config_schema` are required. The `hardware_tiers` block controls which hardware profiles see the app as recommended.

### Step 3 - Update catalog.yaml

Add an entry to `app-catalog/catalog.yaml` under the appropriate section:

```yaml
- id: my-framework
  type: agent-framework
  version: 1.0.0
  name: My Framework
  description: "One-line description matching your manifest"
```

### Step 4 - Open a PR

Submit a pull request. The CI will run the catalog tests automatically. Include a link to the upstream project in your PR description.

---

## Code Style

### Python

- Follow the patterns already in the codebase and keep it readable. CI runs `ruff` (rules `F` and `E9`: undefined names, unused imports and variables, redefinitions, duplicate dict keys, syntax errors) on the Python files your PR changes; run `uv run ruff check <files>` before you push. It is a diff ratchet, so old code you do not touch is not linted
- One concern per module; avoid cross-importing between route files
- Use `async def` for route handlers; use `await` for all I/O
- Persist state with `tinyagentos.atomic_io` (`atomic_write_text` /
  `atomic_write_bytes`), never a hand-rolled write-temp-then-rename: the
  hand-rolled form fsyncs nothing, so a power cut can bring the file back the
  right size and full of NULs. `tests/test_config_atomic.py` enforces this;
  see pitfall 24 in [`docs/contributor-pitfalls.md`](docs/contributor-pitfalls.md)
- Create one-time key material with `atomic_create_bytes`, not
  `atomic_write_bytes`: a write is a *replace*, so two processes that both find
  the file absent both write and the loser keeps using a key that is not on disk
- Await a durable write from async code (`await asyncio.to_thread(...)`): the
  two fsyncs are blocking syscalls and stall the whole event loop

### Frontend

The UI is a React SPA (`desktop/`) built with Vite. Static assets are served from `static/desktop/` after `npm run build`. If you are adding a new UI surface:

- Follow existing React patterns in `desktop/src/` - no server-rendered templates for new features
- ARIA labels are required on interactive elements without visible text labels
- One concern per component; keep API calls in dedicated hooks or service files

### Tests

- Use pytest; fixtures live in `tests/conftest.py` - use them
- Mirror the module structure: `tinyagentos/routes/agents.py` -> `tests/test_routes_agents.py`
- All PRs must pass CI before merge

### Commits

Use conventional commit style:

| Prefix | Use for |
|--------|---------|
| `feat:` | new feature |
| `fix:` | bug fix |
| `docs:` | documentation only |
| `refactor:` | code change with no behaviour change |
| `test:` | adding or updating tests |
| `chore:` | tooling, deps, CI |

Do not include AI tool attribution in commit messages.

---

## Design laws

### No workarounds: it has to work on a first install

If something is missing for a feature to work, file a card for the missing piece
and build it. A fix counts only when a person who installs taOS for the first
time gets it too, without doing anything by hand.

- A flag, an edited config file, a script on one machine or an agreement between
  two developers or agents is not a fix.
- If a stopgap cannot be avoided because something is broken right now, call it a
  stopgap, file the card for the real fix the same day, and remove the stopgap
  when the fix lands.
- Work on a GPU (jobs, benchmarks, changing an engine's model) belongs in the
  taOStask queue, where the owner can see it. Today the queue takes image jobs
  only and is off by default (`TAOS_GPU_QUEUE`). If your kind of job is not
  supported yet, file the card for it and build it into the queue; do not add a
  second way to start GPU work.

Reviews bounce changes that only work because of a step done by hand.

### Live, accessible surfaces

Every taOS surface is a live surface: new or changed UI must auto-refresh and
carry motion per `docs/design/live-surface-law.md`. PRs adding a static screen
get bounced on review.

Every taOS surface is also built for people using assistive technology and for
agents. A screen reader user, a keyboard-only user, and an agent working through
the accessibility tree, the keyboard, the API or screenshots must each be able to
complete the surface's main tasks. In practice:

- every control has an accessible name and role (Qt `Accessible.*` in QML,
  semantic HTML with labels and ARIA on the web, a readable text state in a TUI);
- everything works from the keyboard, in a logical order, with a visible focus;
- controls carry stable identifiers that do not change with language or theme;
- every action has an API or command path for agents, not only pixels;
- meaning never depends on colour alone;
- state changes (progress, errors, notifications) are announced, not only drawn.

Reviews bounce unlabelled controls, mouse-only paths and actions with no agent
path. Not every existing surface meets this yet; the audit is on the roadmap in
`README.md`.

## Testing

Run the full test suite:

```bash
uv run pytest tests/ --ignore=tests/e2e -n auto
```

Run a specific test file:

```bash
pytest tests/test_catalog_sync.py -v
```

The project has a large pytest suite. CI runs against Python 3.12 and 3.13 on every pull request. A dedicated Python 3.11 import-smoke job also runs on every PR targeting dev or master to catch floor-version import regressions; Python 3.11 remains in the nightly shard matrix as well. An advisory Python 3.14 import-smoke job (`py314-import-smoke`, not a required check) confirms the app imports on the newest version `requires-python` admits. A PR cannot be merged until all required checks pass.

Two further gates run on PRs: the file-size ratchet (see "File size gate" below) and, for changes to `scripts/install*.sh` or `install.sh` (and nightly), the **Install E2E** workflow (`.github/workflows/install-e2e.yml`), which runs the real installer from your branch on Debian 13, Debian 12 and Ubuntu 24.04 on amd64 and arm64 and checks the controller comes up healthy and Docker works.

When adding a feature, add tests that cover the new behaviour. When fixing a bug, add a regression test.

Tests that open a unix socket make its folder with `short_socket_dir` (`tests/_short_socket_dir.py`), not under `tmp_path`: a long `TMPDIR` overflows the roughly 107 byte limit on socket paths.

---

## Verifying your work

**A passing signal is a claim, not evidence.** Most bad merges in this project came from something that looked like success without being one. Before trusting a green tick, ask what would have to be true for it to be lying.

Cases that have actually happened here:

- **A PR passed every required check while containing only a version bump.** Green proves the suite ran, not that the work happened.
- **A test file reported green while every test in it skipped.** `pytest.importorskip` is the correct way to land tests ahead of the code they cover, and it asserts nothing until that code exists. Once the implementation merges, confirm the skips became real passes. If the import path in the guard does not match what shipped, they skip forever and look identical to passing.
- **`cmd | tail && echo OK` prints OK when `cmd` failed**, because `&&` sees `tail`'s exit status. Check the exit code of the command that matters.
- **Green on a branch with conflicts tested the old base**, not the result of merging.

Applied to your own changes:

- **If you add a gate, prove it fails.** A check only ever observed passing is unproven where it counts. Make it go red deliberately once.
- **A guard test must fail on the defect it names.** A test that monkeypatches the function it guards, asserts only the case that cannot differ, or uses a fixture that never reaches the guarded branch passes whether the product is right or wrong. Declare what it guards with `@pytest.mark.guards("module:function", replace=[(correct_snippet, defective_snippet)])` and `scripts/check_non_discriminating.py` re-runs it against that broken variant; it must fail there. The gate proves only the DECLARED edit, not the defect you meant: a `replace` that raises on entry, or default mode's `return-none` (no `replace`/`must_kill`), is killed by any test that merely calls the function. So a reviewer must check that the `replace` pair reproduces the real defect, and a default-mode OK proves only that the test reaches the function.
- **Verify a review comment against the code before acting on it**, including automated ones. Bot findings are often wrong, and confidently phrased.
- **Report honestly.** If tests fail, say so and include the output. If you skipped a step, name it. "Done" should mean verified, not attempted.

## Avoiding collisions with other contributors

- **Check whether an open PR already adds the file you are adding.** Two PRs that both create the same path cannot both merge, and whichever lands first silently decides the design. This has cost duplicated implementations of the same feature more than once.
- **Renaming a CI job orphans its required check.** Branch protection matches required checks by name, so a rename means the old name is never reported again and later PRs block on a check that can no longer exist. Keep the old name reported (an aggregate job whose explicit `name:` reproduces it) or update protection first.
- **Stage explicit paths rather than `git add -A`**, which sweeps in untracked files you did not write.

---

## Documentation gate

A gate blocks PRs that change feature code without a matching doc update, unless
the commit that makes the change carries a non-empty `Docs-Reviewed: <why>`
trailer (the trailer is scoped to its own commit, see below). The gate
is configured in `docs/doc-gate.toml`; rules are data, no code changes needed to
add new ones.

### What triggers the gate

The gate fires on **additions, deletions, and modifications** (plain edits count)
for the following trees:

| Change | Requires editing one of |
|--------|--------------------------|
| A route module under `tinyagentos/routes/` is added, removed, or modified | `docs/agent-coordination.md` |
| An installer under `tinyagentos/installers/` or `scripts/install*` is added, removed, or modified | `README.md` |
| A manifest under `app-catalog/` is added, removed, or modified | `README.md` |
| `tinyagentos/auth_middleware.py` is added, removed, or modified | `docs/agent-coordination.md` |

In addition, **any non-test change under `tinyagentos/` or `desktop/src/`**
(docs and assets under those trees included, not only code) requires a
changelog entry: either a line in `CHANGELOG.md`
or a new file under `changelog.d/` (preferred, avoids merge conflicts on the
shared `[Unreleased]` anchor).

Agent-facing changes (agent registry, token auth, the scope-requests store,
`tinyagentos/routes/agent_*.py`, and the MCP surface) also require a doc:
either a page under `docs/agent-manual/` or `docs/agent-coordination.md`
satisfies the rule.

### Test-file exemption

Test files are never structural changes and do not trip the gate. This covers
Python `test_*.py` modules, co-located `__tests__/` directories, and frontend
`*.test.*` / `*.spec.*` files.

### Docs-Reviewed trailer

If your PR trips a rule and there is genuinely nothing to document (or you
already covered it elsewhere), add a trailer line to a commit message instead of
editing a doc:

```text
Docs-Reviewed: no user-facing change, internal refactor only
```

The trailer must have non-empty text after the colon; a bare `Docs-Reviewed:`
does not count. When CI detects the trailer it logs which commit used it, who
authored it, and which files that commit touched.

**A trailer covers only the commit that carries it.** The gate attributes every
non-merge commit in the PR the files it touched (a rename counts under both
names; a merge commit's own diff is skipped and its parents are gated as
ordinary commits). A rule tripped by a file is waived only when every commit in
the PR that touched that file carries a covering trailer. So:

- a trailer on an unrelated or empty ("retrigger CI") commit waives nothing;
- code pushed after the trailer commit is still gated, even to the same file;
- a doc edit or changelog fragment still satisfies a rule from any commit in
  the PR (satisfaction is PR-wide, only the waiver is per-commit).

By default a trailer waives every rule its commit trips. To waive only some,
name them in a leading bracket:

```text
Docs-Reviewed: [routes] no API surface change, handler body only
```

Rule names are the `name` fields in `docs/doc-gate.toml`; a name that matches no
rule waives nothing, and the reason after the bracket is still required. This
is the shape to use on a squash-merged or single-commit PR that legitimately
needs one rule waived but must still carry its changelog fragment: an unscoped
trailer on a single commit waives everything that commit trips, as before.

Run `scripts/install-git-hooks.sh` once to enable local hooks (`.githooks/pre-commit`
and `.githooks/commit-msg`) so the gate runs before you push instead of after you
open the PR. Local hooks are a convenience only: `.github/workflows/doc-gate.yml`
is the authoritative check and runs on every PR regardless of local setup or
`--no-verify`.

To add a new rule, edit `docs/doc-gate.toml` -- rules are data, no code changes needed.

### File size gate

`scripts/check_file_size.py` enforces a line-count ratchet for source files
(`.py`, `.ts`, `.tsx`, `.cpp`, `.h`, `.qml`, `.rs`). Files at or under 500 lines
are not checked. For files over 500 lines, a PR may not increase the line count
above the value recorded in `docs/file-size-baseline.json`.

- A changed file that grows past its baselined count fails the gate.
- A new file over 500 lines fails unless the PR body carries a trailer:
  `Size-Reviewed: <why>`.
- Files that shrink should lower their baseline entry. Regenerate the baseline
  with `python scripts/check_file_size.py --write-baseline`.

The CI job runs on pull requests to `dev` and `native` (`.github/workflows/file-size-gate.yml`).

---

## Architecture Overview

```
tinyagentos/
  app.py               # FastAPI application factory, lifespan, route registration
  config.py            # Platform config, hardware detection
  routes/              # One module per feature area (160+ route modules)
  templates/           # Minimal: only agent_debugger.html remains (frontend is a React SPA)
  channel_hub/         # Framework-agnostic messaging (8 connectors + message router)
  adapters/            # Framework adapters (24+ adapters, varying size)
  cluster/             # Distributed compute (worker registration, task routing, optimiser)
  worker/              # Cross-platform worker apps (system tray, Android, iOS)
  *_store.py           # Data layer: top-level BaseStore subclasses (one SQLite file per store)
app-catalog/           # YAML manifests for installable apps (130+ apps)
tests/                 # pytest test suite (the full suite)
```

Routes are registered in `app.py`. Route modules access stores via `request.app.state` (dependency injection set up in the app lifespan) - they do not import stores directly. The frontend is a React SPA; `templates/` is minimal and only used for the agent debugger page.

---

## Contact

Questions not suited for a GitHub issue? Email info@taos.my.
