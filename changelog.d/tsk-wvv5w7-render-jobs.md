### Added

- **Render jobs on the graphics queue.** taOS can now render a Blender scene on the graphics card through the same queue as pictures. The engines that need the card to themselves are unloaded first and loaded again afterwards, also when the render fails, is cancelled or runs out of time.
  - **How to use it:** `taosctl gpu render submit|status|fetch|cancel`, or `POST /api/gpu/render-jobs` with the `.blend` as the request body and first and last frame, width, height, samples, PNG or EXR, the graphics memory it needs and the longest run time as query parameters. Agents need the new `gpu_render` right and see only their own renders.
  - **Long films** render in turns of at most 20 minutes (`render_turn_s`). The card is given back between turns only when somebody waits, and the render continues at the first missing frame, also after a restart of the controller. Films may have up to 100,000 frames. A short loss of the connection to the render engine (up to 60 s) does not end a render.
  - **Cancel** works while it renders.
  - **A new engine kind, `blender`**, with its own control service (`blender-ctl`). An engine with `gpu: "none"` renders on the processor.
  - **Not yet:** the Store cannot install an engine next to a card, so it does not offer Blender, and `blender-ctl` has to be set up where the card is before renders can run.
  - **Upgrade:** the queue database gains the columns `kind`, `settings` and `cancel_requested` by itself; existing jobs are image jobs, unchanged. Nothing changes while `TAOS_GPU_QUEUE` is off.

### Changed

- `GET /api/gpu-queue/jobs/{id}` and its artifacts also answer for render jobs, with `kind`, frames done and total, events and one artifact per finished frame. `DELETE /api/gpu/jobs/{id}` also stops a render that is running. The image job routes (`/api/images/jobs/{id}`) answer 404 for a render.

### Security

- **A scene is treated as hostile.** Blender runs inside bubblewrap with no network, a read-only system, one writable folder and the file's scripts switched off. Without bubblewrap nothing is run. Everything the scene uses must be packed into the file.
- **Limits before anything is stored.** The caller and the declared size are checked before the upload is read; scenes are capped by `render_max_scene_mb` (2 GB) and returned frames by their width and height.
- **Own renders only.** Another person's or agent's render reads as not found. The built-in agent needs the `gpu_render` right like any other agent.
