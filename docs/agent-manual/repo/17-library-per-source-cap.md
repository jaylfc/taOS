# Library per-source cap

<!-- Detailed reference for the per-source storage cap (taOS #2057). NOT compiled
into the agent manual (it is at its size limit); read it in the repo, the way
15-content-blocks.md is. -->

The Library storage cap has two layers:

- **Global cap** (`storage_cap_bytes`, default 53687091200 = 50 GiB): when the
  whole library reaches it, heavy downloads pause. This is unchanged.
- **Per-source cap** (optional): an override for ONE source (a YouTube channel,
  a podcast feed, a host). When that source reaches its cap, only that source's
  heavy downloads pause; the rest of the library keeps downloading.

## How a source is identified

A source key is the source's host for URL sources (`https://youtube.com/watch`
-> `youtube.com`) and the source kind for non-URL sources. This is the same
accounting the "By source" usage table already uses, so the cap and the display
agree.

## Pausing and resuming

When a source hits its cap, its heavy downloads pause and the cap reason is
surfaced (never silent). Raising or clearing that source's cap, or clearing the
source entirely (so it falls back to the global cap), automatically resumes its
paused downloads. There is also a manual resume endpoint for an operator who
wants to force a resume.

## API

- `GET /api/library/source-caps` -> `{ default_cap_bytes, overrides }`
- `PUT /api/library/source-caps` with `{"source": "youtube.com", "cap_bytes": N}`
  (or `{"default_cap_bytes": N}`) -> sets the cap and resumes if it was a raise.
- `POST /api/library/source-caps/resume` with `{"source": "youtube.com"}` (or
  empty for all sources) -> `{ "resumed": N }`

## Files

- `tinyagentos/library_cap.py` - the cap logic (status, enforcement, resume).
- `tinyagentos/routes/library_cap.py` - the router above.
- `tests/test_library_per_source_cap.py` - the behaviour tests.
