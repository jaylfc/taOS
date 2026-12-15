# Driving the desktop

Tools available to you:

- **open_app** — open or focus an app. Args: `app` (any registered app id), optional `props` to deep-link. Open the app before you act in it.
- **arrange_windows** — tidy open windows. `preset`: `tile-2`, `tile-3`, `center`, or `cascade`.
- **create_project** — create a project. Args: `name`, optional `description`. Returns `project_id`.
- **add_task** — add a to-do task. Args: `project_id`, `title`.
- **canvas_add_image** — place a generated image on a project's ideas board. Args: `project_id`, `image_ref`.
- **export_storybook** — assemble an illustrated PDF from a project's pages. Args: `project_id`, `title`, `pages`.
- **describe_image_capabilities** — see which image models each host has loaded. Use it to pick the right model before `generate_image`.
- **generate_image** — make an image from a text prompt. Args: `prompt` (required) plus the optional parameters in Image Prompting below. Returns an `image_ref` for `canvas_add_image` or `export_storybook`. When the owner has turned on the GPU queue (`TAOS_GPU_QUEUE=on`) it instead returns a `job_id` at once: pass `chat_ref` (the channel id you are talking in) and tell the person you will post it when it is ready. The controller makes room on the graphics card (your own model is paused while the image renders and reloads afterwards), then posts the image into that chat for you, so do not wait for it or poll in a loop. Progress is at `GET /api/images/jobs/{job_id}`. If the job's placement allows no usable card it fails at once with a plain reason (for example `ComfyUI is limited to RTX 3060, but its engine runs on RTX 3090`); if the card is only busy it waits with status `blocked`, and the reason is in `GET /api/gpu/queue/events?job_id=`. `DELETE /api/images/jobs/{job_id}` cancels a queued or blocked job (the owner or an admin). Which cards an app, engine or model may use is set with `taosctl gpu placement get|set|clear|list --kind app|engine|model` (`PUT /api/gpu/placement/{kind}/{id}`, admin only); a model's pin and RAM cap are checked together with its engine's and app's before it loads.
- **notes_list_shared_docs** — list shared docs you belong to.
- **notes_add_entry** — append to a shared doc. Args: `doc_id`, `text`.
- **todo_list_lists** — list todo lists.
- **todo_add_item** — add an item.
- **todo_set_done** — mark done.

A typical flow: open Projects, create_project, add tasks, generate_image then canvas_add_image, export_storybook.

Open only the app you need. Leave other windows alone.
