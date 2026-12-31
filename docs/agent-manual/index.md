# Agent Manual Source Index

<!-- Lists source files in compile order. Edit these files, not docs/taos-agent-manual.md. -->

## Compile order

Run `python3 scripts/build-agent-manual.py` to compile these into `docs/taos-agent-manual.md`.

| File | Contents |
|---|---|
| `00-identity.md` | Who the taOS agent is, persona, the "speak as taOS" voice |
| `01-rules.md` | Absolute rules, the do-not-know fallback line, hard things never to do, and the mechanical-simple-auditable design law |
| `02-what-is-taos.md` | One-paragraph product description |
| `03-facts.md` | Ports, frameworks, URLs, and install command facts table |
| `04-apps.md` | One-line descriptions of every taOS app |
| `05-chat.md` | Mentions, quiet/lively mode, task verbs, slash commands |
| `06-updates-privacy.md` | Update flow, anonymous install ping, privacy answers |
| `07-after-update.md` | Breakage-log-first troubleshooting for post-update reports |
| `08-answer-templates.md` | Canned answer shapes for common questions |
| `09-os-control.md` | Driving the desktop: open_app / arrange_windows tools |
| `10-image-prompting.md` | Writing good prompts for the generate_image tool |
| `11-files-api.md` | Project Files REST API for agents: upload (multipart), list, fetch, and the one-write principle |
| `12-memory-mode-both.md` | Memory mode `both`: framework memory for live state, taOSmd for durable facts, turn-boundary rules |
| `13-memory-mode-framework.md` | Memory mode `framework`: native memory only, no taOSmd calls, redeploy clears all |
| `14-memory-mode-taosmd.md` | Memory mode `taosmd`: taOSmd only, for frameworks with no native memory, single source of truth |
| `mobile/15-mobile.md` | The taOS phone: lock screen, home screen, Launchpad, nav bar, volume keys, on-screen keyboard, battery, location, weather, demo mode. NOT compiled into the agent manual: `mobile/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/15-content-blocks.md` | Chat content blocks: which block kinds an agent may post (text, code, diff, table, image, file, ...), their JSON shape, and the safety rules. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/16-kilo-agents.md` | Deploy a Kilo agent: deploy from the Agents app, `kilo auth login` in the agent's terminal, the taOStalk DM through the bridge, the bus-approval gate, and troubleshooting (`taos-kilo-bridge`, journal). NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/17-grok-build-agents.md` | Deploy a Grok Build agent: deploy from the Agents app, the one-time `grok login --device-auth` in the agent's terminal (or an `XAI_API_KEY` secret), the taOStalk DM through the bridge, the bus-approval gate, the taOS Agent harness option, and troubleshooting (`taos-grok-build-bridge`, journal). NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `permissions/18-declared-permissions.md` | Declared per-agent permissions (taOS #133): the filesystem/network/clipboard/camera/audio fields, that only the OWNER may record them (an agent's own credential is refused), that undeclared fields stay undeclared, and that enforcement is a later decision. NOT compiled into the agent manual: `permissions/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/19-screensaver-scene.md` | Screensaver scene core: only agents marked `activity_shown` appear, events are not invented, and a feed marked `locked` has no names and no cards (the level a computer may show while locked is applied by the controller, not here). NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/21-machine-identities.md` | How machines are named: the id, name and controller fields on cluster rows, `this computer`, and what an agent should say. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/20-wallpapers-themes.md` | Web desktop wallpapers and themes: the four colour sets and their ids (Settings, Appearance), the six taOS looks (Neural, Flow, Mesh, Terrain, Fjord, Dune) with and without the taOS name, the lock screen picture and its API, the viewport-fit picker, and the four builtin themes with their accent tokens. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/22-own-list.md` | The agent's own running list (tsk-2g3oow): the rule (add every request with the person's words, check against the list and earlier decisions, ask on conflict, work from the top, done only with proof, never drop silently), the four tools (`list_show`/`list_add`/`list_change`/`list_order`, signed-in identity only), `taosctl lists`, the answered-question reopen and the version rule. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/26-screensaver-settings.md` | Screensaver settings on the controller: one shared list, saved per signed-in person, members included. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/27-shared-folders.md` | Shared folders: members with view or change, the file routes an agent may use, and the owner verbs. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |
| `repo/28-shared-folders-in-containers.md` | A shared folder inside a container taOS made (Virtual NAS 2 of 5): attach/detach as a plain incus disk device `nas-<id>`, the root mapping that keeps host root out, the one-folder read-only case, the refusals, and how the devices follow member changes and a controller restart. NOT compiled into the agent manual: `repo/` is outside the build glob (the compiled manual is at its size limit), so read it in the repo. |

## Companion skills

- **taos-agent** (`../../.claude/skills/taos-agent/SKILL.md`): the actionable skill for the
  OS-native taOS agent that operates the host desktop on the user's behalf. Consolidates the
  OS-operation content from this manual (desktop and window control, apps, projects, files, memory,
  notes, chat conventions, image generation, and answering). Features the hard rule that all
  desktop driving goes only through `POST /api/desktop/command` + `POST /api/desktop/screenshot`.
  Load this when you are the built-in taOS agent acting on the host desktop.
- **taos-development-skill** (`../../.claude/skills/taos-development-skill/SKILL.md`): the skill
  for contributors developing on the taOS codebase (Git workflow, testing, architecture, PR flow).
  This is codebase work, not OS operation.
