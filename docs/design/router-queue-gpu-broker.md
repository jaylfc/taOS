# taOS smart router, job queue and universal GPU broker: design

Draft, 2026-12-15. Code citations: `origin/dev` at 2c107b877. Section 1 is checked facts; sections 2 onward are proposals.

## 1. Facts (checked)

**In the taOS tree**

- F1. The GPU arbiter starts at boot (`tinyagentos/app.py:1503-1512`). It has `submit_gpu` with `op`, `model`, `backend_name` (`scheduler/gpu_arbiter.py:321-328`), `pause`/`resume` (:171, :184), `queue_position` (:869), `cancel_op` (:884), priority eviction with lower number more urgent (:632-645), and one VRAM ledger shared with model loads (:110-124).
- F2. Nothing in production calls `submit_gpu`. Its only other occurrence is a docstring (`gpu_arbiter.py:79`). The rollout flag `gpu_queue_mode()` exists (`gpu_queue_flag.py:19`) and has no caller.
- F3. Chat bypasses the arbiter; the gateway records residency through `begin_use`/`end_use` (`llm_gateway/forward.py:297-320`). Per the research reports (not re-checked), the tree has no Strata code, and Strata has no "off" profile that releases all VRAM.
- F4. Idle unload is real: three unloaders (`backend_unload.py:73-75`) called by the TTL idle sweep (`app.py:1728-1758`); the docstring's "no production caller" (:34) is stale. Single-model llama.cpp and vLLM are not unload-capable (:26).
- F5. Every VRAM probe reads only the first GPU: `gpu_arbiter.py:41`, `system_stats.py:72` (`read_nvidia_vram`, documented as "the first NVIDIA GPU", :54), and `scheduling/resource_manager.py:64`. The shared ledger uses `read_nvidia_vram` (`vram_reservation.py:309-311`), so admission cannot see a second card. Hardware detection already parses one row per GPU (`hardware.py:622-670`).
- F6. The image tool blocks the agent turn up to 120 s (`tools/image_tool.py:218, 237`). The image route offers only `npu-rk3588` and `cpu-inference` (`routes/images.py:263-267`) with `estimated_memory_mb=0` (:289).
- F7. The ComfyUI client supports `POST /prompt`, polling `/history`, and `GET /view` (`asset_gen/comfyui_client.py:85, 119`). It has no websocket progress, no `/free`, and no interrupt.
- F8. The ComfyUI catalog entry is a Docker-method service, GPL-3.0 (`app-catalog/services/comfyui/manifest.yaml`).
- F9. Catalog containers get no GPU unless granted. The Docker backend's create path ignores `devices` and builds no `--gpus` (`containers/docker.py:153-170`), and the Docker installer's generated compose has no GPU reservation (`installers/docker_installer.py:193-395`). Only the LXC installer attaches a GPU, from a manifest `gpu:` block plus PCI addresses granted at install (`installers/lxc_installer.py:280-340`). Outside the catalog, a browser container and one script use `--gpus all` (`worker/browser_container.py:206`, `scripts/install-flux-fill.sh:148`).
- F10. An agent GPU lease API exists (check, claim, release, request, renew: `routes/a2a_gpu_lease.py:661-1062`); claims become TTL cluster leases the arbiter subtracts at admission (:18-23).
- F11. The taOSmd job queue treats a higher number as more urgent (`scheduling/job_queue.py:77-80`).
- F12. The Hermes manifest declares `skills: none` (`app-catalog/agents/hermes/framework-integration.yaml:21`). How Hermes would call a taOS tool (MCP or its plugins) and whether it accepts a late result are unverified.
- F13. The July GPU work queue design proposes SSE events `gpu.queue.update` and `gpu.residency.update` on the existing event stream (`docs/design/2026-07-17-gpu-work-queue.md:238-248`) and records starvation aging as missing (§8.3).

**Upstream** (F14 and F15 per the research reports, not re-read for this doc)

- F14. ComfyUI has `/prompt`, `/queue`, `/interrupt`, `/history`, `/view`, `/system_stats` (per-device VRAM), `/ws` progress and `/free`. `/free` only sets a flag, so release is not confirmed. The `--cuda-device` flag pins it to one card. Sources: [server.py](https://github.com/comfyanonymous/ComfyUI/blob/master/server.py), [cli_args.py](https://github.com/comfyanonymous/ComfyUI/blob/master/comfy/cli_args.py).
- F15. llama.cpp server router mode exposes `GET /models`, `POST /models/load` and `POST /models/unload`, with each model in a child process ([server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)). vLLM sleep mode offers `/sleep` and `/wake_up` ([docs](https://docs.vllm.ai/en/latest/features/sleep_mode.html)).
- F16. cuda-checkpoint suspends one process's CUDA state: it finishes submitted work, copies device memory to host memory and releases the GPU. Driver 550+ ([NVIDIA blog](https://developer.nvidia.com/blog/checkpointing-cuda-applications-with-criu/)); process trees with CRIU from 570, GPU migration from 580, non-x64 from 595, `cuIpcGetMemHandle` IPC from 610. UVM and `cuMemExportToShareableHandle()` IPC memory are unsupported, and on error it "does not attempt to keep the process in a good state" ([NVIDIA/cuda-checkpoint](https://github.com/NVIDIA/cuda-checkpoint)).
- F17. Restore onto a different GPU requires it to "have enough memory and be of the same chip type as the old GPU" ([CUDA driver API, checkpointing](https://docs.nvidia.com/cuda/archive/13.4.2/cuda-driver-api/cuda_driver_api/group__CUDA__CHECKPOINT.html)).
- F18. CRIU cannot dump a task that holds an open character device, or an application connected to a real X server ([What cannot be checkpointed](https://criu.org/What_cannot_be_checkpointed)). CRIU's CUDA plugin drives cuda-checkpoint ([GPU checkpointing](https://criu.org/GPU_Checkpointing)); a suspended process "no longer refers to GPU hardware" (NVIDIA blog above).
- F19. The CRIUgpu paper ([arXiv 2502.16631](https://arxiv.org/html/2502.16631v1)) measured training only, on data-centre and workstation cards: an 8B model on an H100 took 77 s to checkpoint and 39 s to restore (56 GB image). Restore needs the same GPU type and order; a frozen cgroup blocks the CUDA lock, so the plugin seizes processes by ptrace; lock timeout defaults to 10 s. No source covers GeForce cards either way.
- F20. The cgroup v2 freezer stops every process in the group until it is unfrozen ([kernel docs](https://docs.kernel.org/admin-guide/cgroup-v2.html)). It says nothing about releasing resources.
- F21. CRIU's amdgpu plugin checkpoints ROCm (KFD) workloads; restore needs equal or greater VRAM and firmware ([man page](https://man.archlinux.org/man/extra/criu/criu-amdgpu-plugin.1.en)). No equivalent was found for Intel or other vendors.
- F22. MCP Tasks (spec 2025-11-25, experimental) gives task ids, five statuses (`working`, `input_required`, `completed`, `failed`, `cancelled`), `tasks/get|result|cancel|list`, `ttl`, `pollInterval`, and authorisation binding; no priority, placement or resource fields ([spec](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks)). The sway IPC tree gives every window its `pid` and `app_id`, and emits window events ([sway-ipc(7)](https://man.archlinux.org/man/sway-ipc.7.en)).

## 2. Shape of the system

One broker engine in taOS owns every GPU on the machine: a deterministic SQLite bundle queue that works without the labelling model, and a per-GPU ledger. The arbiter (F1) becomes its core, fixed to see every card (F5). The taOSmd job queue stays separate; it serves memory jobs and orders priority the other way (F11).

| Tier | What it is | How the broker controls the GPU |
|---|---|---|
| 1 | Queue-native engines with taOS adapters (Strata, llama.cpp router, the system ComfyUI that taOS drives as a black box, vLLM later) | Full contract (section 6): load, unload, pause points, estimates |
| 2 | Any HTTP-API GPU app, including a ComfyUI or Ollama the person installs and uses directly | A per-app virtual endpoint queues requests. A Tier 2 app also holds a Tier 3 lease, because it keeps VRAM between requests |
| 3 | Opaque GPU apps with no usable API | GPU access is a lease, with mechanical switches: unload, pause, checkpoint, stop |

The tiers stack: Tier 2 is Tier 3 plus a request door; Tier 1 adds the contract.

## 3. Tier 2: virtual endpoints

- Each Tier 2 app gets an endpoint at `/gpu/<app-id>/...` on the controller. The app's real port stays bound to localhost, as today (F9, docker.py:147-150).
- Each request becomes a bundle and is forwarded when it reaches the front and the app's lease is active.
- The endpoint never times out on its side, and sends keep-alives where the protocol allows (SSE comments, websocket pings).
- **Limit:** the broker cannot stop a client's own read timeout. For such clients the endpoint offers an async form (immediate `202` with a job id and result URL) and publishes the expected wait.
- **The app's own UI** (for example ComfyUI's web page) is served only through the taOS proxy, so the requests it makes to its own backend are queued too.
- **Band:** a request from the app's UI with a live session from a person is band 0; requests from agents, scripts and batch callers are band 2.
- **Protocol shims:** OpenAI-style chat and Ollama queue per request (Ollama unloads with `keep_alive: 0`, F4). ComfyUI queues one `/prompt` per job, relays `/ws`, and unloads with `/free` plus a `/system_stats` poll (F14). An unknown HTTP app gets plain FIFO with no unload, so it behaves as Tier 3.

## 4. Tier 3: GPU leases and mechanical switches

**Grant.** A container has no GPU unless granted (F9 already holds). The static install-time grant becomes a **lease**: the app asks, the broker queues the request like any bundle, and the device is attached for the lease's duration. The lease extends the existing cluster lease (F10), not `scheduling/leases.py`. Whether incus can hot-add and hot-remove GPU devices on a running container is unverified (open question 3).

**Reclaiming the card.** When a higher-class bundle needs the card, the broker walks this ladder and stops at the first step that frees enough memory:

1. **Ask.** If the app has an unload call (Tier 2 shims), use it. Confirm through per-process VRAM (`nvidia-smi --query-compute-apps`).
2. **Checkpoint (opt-in, NVIDIA, headless only).** The order matters, because a frozen process blocks the CUDA lock (F19). Proposed order, to verify in the lab, since CRIU's CUDA plugin may drive (a) and (b) itself:
   - (a) Lock the CUDA state with cuda-checkpoint, with a 10 s timeout.
   - (b) Checkpoint it, which moves device memory into host RAM and releases the GPU (F16).
   - (c) Freeze the cgroup.
   - (d) If "save sessions to disk" is on, dump the process tree to disk with CRIU.

   Restore reverses the steps on the **same chip type** (F17). A session from the 3090 can never land on the 3060.
3. **Freeze** the cgroup (F20). Inference, unchecked: the app keeps its VRAM, so this frees compute only and helps only if the new job fits beside it.
4. **Wait out the lease** and decline renewal.
5. **Stop and restart,** with consent (or a standing "always allow"). Unsaved GPU state is lost.

**Where checkpointing will not work:**

- Apps with a window: CRIU cannot dump apps attached to a display server (F18). Inference: this covers Wayland clients and graphics contexts too.
- Apps that use UVM, or unsupported IPC memory (F16).
- Restore onto a different chip type (F17).
- Hosts without the RAM (or disk) to hold the VRAM image: a full 24 GB card needs 24 GB free.
- AMD with ROCm can use the amdgpu plugin later (F21). Intel and other vendors fall back to steps 3 to 5.
- Speed: published numbers are tens of seconds to minutes (F19), so this parks long jobs; it is not a quick switch.

A failed checkpoint can break the process (F16), so it stays opt-in per app.

## 5. Universal waiting indicator

- The shell maps every window to a pid and `app_id` (F22), and the broker maps every bundle and lease to an app and cgroup. Web-view windows, whose pid is the browser's, are matched through the shell's app registry instead. No code goes into the app.
- **On the app's window** the shell draws a slim bar: state (queued, loading, running, paused), position ("2nd in line, about 40 s"), and **Let others go first**, **Cancel**, **Details**.
- **Paused (frozen) apps** also get a dimmed overlay, "Paused while the graphics card helps another task". Input is blocked, so clicks do not pile up.
- **A notification** fires when the wait is longer than 10 s, and when the app resumes.
- **Chat jobs** show a job card in the thread. Headless apps show their state in the Store's app page, the job list and a notification.
- Web desktop and phone show it in the job list and notifications; TUI apps get a status line.

## 6. Engine adapter contract (Tier 1)

```
describe()            -> {engine, devices[], unload_capable, pause_points, checkpoint: none|cuda|rocm}
memory_needed(job)    -> {mib, source: declared|measured}
estimate(job)         -> {load_s, run_s}            # learned EWMA, declared fallback
load(model, device)   -> resolves when ready()
ready()               -> unloaded|loading|ready|draining|failed
unload(model)         -> freed_mib, confirmed by per-GPU probe; hard stop if not freed
resident()            -> [{model, device, vram_mib, in_flight}]
run(job, progress_cb) -> result ref
safe_point()          -> awaits next pause point (between turns, between prompts)
cancel(job_id)
checkpoint()/restore()  # only when describe() says supported
```

The first adapters are Strata, the llama.cpp router (unload-capable, F15) and ComfyUI (F7 extended with `/ws`, `/free` and `/interrupt`).

## 7. Bundle format

Ingress keeps standard shapes (OpenAI chat, ComfyUI workflow). The broker wraps each request in `taos.job.v1`:

```
{id, group_key: engine:model:profile, engine, model|workflow_ref, inputs (refs),
 class, app_priority: bool, requester: {person, agent_id, app_id},
 placement: {devices: [gpu uuid]|any-local, privacy: local_only|lan|cloud_ok, data_bytes},
 est_vram_mib, deadline?, max_wait_s, callback: {kind: chat|bus|webhook|poll, target},
 correlation_id, audit: [events]}
```

Compared with MCP Tasks (F22): adopt its outward lifecycle for agents (job id as task id; `working` covers queued, loading and running, with detail in `statusMessage`; `tasks/get|result|cancel|list`; authorisation binding). Do not adopt it as the bundle: it has no priority, placement, privacy, memory or grouping fields, and it is experimental. Keep the mapping in one adapter so spec changes touch one file.

## 8. Priority bands

Order key: `(band, effective_priority, per-person round robin, seq)`; lower band first.

| Band | Who |
|---|---|
| 0 | A person waiting in a live chat or live app session (interactive) |
| 1 | Agent work a person is watching (job card open) |
| 2 | App requests (Tier 2 and Tier 3 leases) |
| 3 | Agent background and scheduled jobs |
| 4 | Maintenance (memory enrichment, pulls, bulk renders) |

- **App priority toggle:** top of the app's own band; never a higher band, never ahead of band 0.
- **Starvation aging:** after `aging_after` (default 120 s, 600 s for band 4) a job moves up one band, but never into band 0. Past `max_wait_s` it takes the next free slot on its device that no band 0 job is waiting for; band 0 always wins.
- **People take turns:** round robin between people within each band; one person's priority apps share one top slot.
- **Bundles:** same `group_key` runs back to back, capped at 5 jobs or 60 s; a band 0 arrival breaks in at the next `safe_point()`. After a bundle, reload the device's pinned or learned default (pin wins).

## 9. Per-GPU memory

The second-card bug (F5) is fixed first: one probe returning rows keyed by GPU UUID (reusing the `hardware.py` parser), a ledger that reserves per device, and a device on every job, lease and residency record. Per-process VRAM ties allocations to an app's cgroup, which measures Tier 3 leases and catches leaks after `/free`.

## 10. Privacy and placement

Jobs default to `local_only` and run only on devices their placement lists; people may pin an app or agent to a card. Results land in the requester's workspace. Others see only "another person's task", never the prompt. Checkpoint images are per user, encrypted at rest, and deleted with the app. `data_bytes` prices data movement once cluster placement arrives.

## 11. Faces and the agent/API path

- **Faces:** Observatory (per-GPU lanes, queue, residents, leases, audit, pins); the native shell's window bar and a GPU panel; TUI `taos gpu queue|lease|pin|cancel`.
- **One API, every face,** authorised as the caller's own identity: `/api/gpu/jobs` (submit, get, cancel, bump; bump only on your own jobs or as admin), `/api/gpu/leases` (request, renew, release), `/api/gpu/pins`, `/api/apps/{id}/gpu-priority`, `/api/apps/{id}/gpu-sessions`, `/api/gpu/devices`, and SSE `gpu.queue.update` (F13). Agents reach the same calls through the MCP Tasks mapping.
- **Audit:** every decision writes an event with its inputs (band, aging, ledger state).

## 12. Store policy

| Tier | In the Store now | Label |
|---|---|---|
| 1 | Engines with a shipped adapter | Built for taOS |
| 2 | HTTP apps with a protocol shim (ComfyUI, Ollama, OpenAI-style servers) | Queued by taOS |
| 3 | Headless GPU apps only, once leases ship. GUI GPU apps wait, because they cannot be checkpointed (section 4) and need hot attach proven first (open question 3) | Takes turns on the graphics card |

- **Apps from outside the Store** get no GPU unless the person grants a lease in Settings, after a warning. They run as Tier 3 with switches 3 to 5; checkpointing only if the person turns it on.
- Until Tier 3 ships, Store GPU apps outside Tiers 1 and 2 are hidden on GPU hosts.

**Label for Tier 3.** "Uses GPU via lease" reads as jargon. Options:

- **A. "Takes turns on the graphics card" (recommended):** says what happens, with no jargon.
- B. "Shares your graphics card": warmer, but every GPU app shares the card, so it explains less.

**Hover text** (two sentences max, then "Learn more" to the Help page below; true even without checkpoint support):

- **Built for taOS:** "This app works hand in hand with taOS to share your graphics card fairly. It loads and unloads its models on its own when other tasks need the card."
- **Queued by taOS:** "taOS lines up this app's requests so it shares your graphics card fairly. If the card is busy, requests wait their turn instead of failing."
- **Takes turns on the graphics card:** "This app shares your graphics card with the rest of taOS. When another task needs the card, the app may pause until it is free, and taOS shows you its place in line."
- **Not checked by taOS** (outside the Store): "taOS cannot see inside this app, so it gets the graphics card only if you allow it. If it has to give the card back, taOS asks before closing it."

Help page outline, *Sharing your graphics card*:

- Why apps take turns: one card has limited memory, and live chats always go first.
- What you will see: the bar on a waiting app's window, its place in line, and the notifications.
- Pausing and saving sessions: what "save sessions to disk" does, which cards and apps support it, and the RAM or disk it uses.
- Your controls: priority toggle, "Let others go first", pin an app to a card, and stopping a stuck app.
- Apps from outside the Store: how to grant GPU access, and the risks.

## 13. Phases

1. **Slice 1, "Hermes chat, then an image in chat"** on a desktop with an RTX 3090 and an RTX 3060:
   - Per-GPU probe and ledger (F5).
   - Wire the arbiter for real behind `TAOS_GPU_QUEUE` (F1, F2).
   - Extend the ComfyUI client with `/ws`, `/free` plus a confirmation poll, and `/interrupt` (F7), and pin it to the 3060 with `--cuda-device`. The catalog ComfyUI (F8) gets no GPU today (F9), so add per-device GPU support to the Docker backend (or move ComfyUI to LXC) and grant it the 3060.
   - Pin chat (Strata) to the 3090; unload only idle models on the 3060.
   - Expose an async `generate_image` to Hermes over MCP that returns a job id (F6, F12), and post the result into the chat with a job card.
   - The first end-to-end test (decided 2026-12-15) runs everything on ONE card, the 3090, so the Strata swap path is in slice 1, not later: a Strata adapter over an engine control contract (unload, status, load, ready), the queue unloading Strata for the image job and reloading it afterwards. Placement then moves images to the 3060 as a setting, not code.
2. Bands, aging, round robin, app priority toggle, Observatory lanes, TUI.
3. Tier 2 virtual endpoints (Ollama, ComfyUI shims) and the window bar.
4. Tier 3 leases, freeze, stop and restart with consent, Store labels.
5. Opt-in checkpointing for headless NVIDIA apps after a GeForce lab test (F19 gap); AMD later.
6. Later: learned defaults, labelling model, cluster and cloud placement, Strata careful-profile escalation.

## 14. Decisions (2026-12-15)

1. Tier 3 lease: 10 minutes, renewed while the app is active.
2. Checkpointing: off by default; the person opts in per app.
3. Lease attach: lab-test incus GPU hot add and remove; fall back to restarting the container with the device.
4. Apps from outside the Store asking for a GPU: allowed after an explicit grant, as Tier 3 without checkpointing.
5. Hermes image tool: an MCP tool that returns a task id; the result is posted to the chat and Hermes is woken by a channel message.
6. Admin priority across people: an admin setting. The default is that everyone takes turns; an admin may allow their priority apps to outrank other people's queued (never live) jobs.
7. Agent-facing job API: mapped onto MCP Tasks now, in one adapter.
8. Gaming mode: work on the freed cards moves to other machines, else to the queue fallback, else waits. Detection suggests and the person confirms; there is also a manual toggle.

## 15. Gaming mode and fallback

**Gaming mode** frees chosen graphics cards for a game or any heavy app, then returns them.

- **Turning it on:** a toggle in the top bar and in Settings, and `taosctl gaming on|off` for agents. When taOS detects a full-screen game (the existing detector, `tinyagentos/scheduling/gaming_detector.py`), it asks "Turn on gaming mode?" with "Always for this game" and "Not now". It never switches on silently.
- **Which cards:** on a multi-GPU machine the person picks which cards to free. The default is the card driving the displays, and the shell knows which card that is. A single-GPU machine frees its only card.
- **What it does:** the broker stops admitting jobs to the freed cards and asks Tier 1 engines to unload at a safe point. It pauses Tier 2 endpoints and freezes or ends Tier 3 leases, using the same switches as section 4 and never stopping an app without consent. Then it confirms the memory is free and shows "Card ready for gaming".
- **Rebalance:** the work that was on those cards is placed again across the cluster. Models and queued jobs move to other machines that fit and are allowed to run them (section 10). Work that cannot move goes to the queue fallback below, if the job allows it. Anything else waits and resumes when gaming mode ends. The person sees a short summary: "3 jobs moved to the Pi, 1 sent to cloud, 2 waiting".
- **Turning it off:** the cards come back and the default models reload (learned default, pin wins). Waiting work resumes in queue order.
- **Faces:** a top-bar indicator while on, an Observatory lane, and the same state readable through the API.

**Queue fallback (global).** For each function (chat, code, image, embeddings, speech-to-text, text-to-speech), the person can set an ordered fallback chain of local machines, community endpoints and cloud providers, each with a model choice. The broker uses the chain when the local queue cannot serve a job within its deadline, or during gaming mode. Rules:
- A job marked local-only (privacy rule, section 10) never leaves the person's own machines; it waits instead.
- Per-provider spending caps, and a cap per day, come from the gateway's existing usage and cost tracking. When a cap is hit, that step is skipped.
- Every fallback is recorded on the job ("ran on <provider>/<model> because the 3090 was in gaming mode"), so nothing is silent.
- An agent can read and set the chains through the API.


## 16. Placement settings per app, engine and model

Every app, engine and model has a placement record the broker obeys. The defaults keep today's
behaviour.

- **Cards:** "Any card" (default), one named card, or a named set of cards. A set can be marked
  **Combine memory** for engines that can split one model across cards (tensor or layer split). Then
  the broker treats the set as one pool, and the job needs every card in the set to be free.
- **Memory caps:** an optional RAM cap (applied as the container or cgroup memory limit) and an
  optional VRAM budget per card, which the ledger reserves before admission.
- **Exclusive:** the engine needs a card to itself (for example a chat model that fills the card).
  An exclusive engine on a card means anything else for that card first unloads it, through its
  adapter.
- **Pinned default:** the model to reload on that card when the queue is idle (pin wins over the
  learned default).

The Cluster app shows these settings on each engine, app and model as a simple "Runs on" picker
(Any card / a card / these cards, with Combine memory under Advanced) and a memory slider under
Advanced. The same settings are available through `taosctl placement get|set` and the API, so agents
can manage them. Gaming mode (section 15) temporarily removes the freed cards from every placement
without changing the stored settings.
