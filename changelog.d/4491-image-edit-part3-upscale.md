### Added

- Image Edit service: `POST /v1/upscale` — Real-ESRGAN
  (realesr-general-x4v3, BSD-3-Clause) upscaling at 2x or 4x, from
  weights exported from the official release by a pinned build step
  and bundled with the service. Results over the new
  `TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION` limit (default 8192) are
  refused before any pixel is decoded. `/api/images/upscale` now
  prefers the image-edit service when the catalog names the upscale
  capability for it, falling back to IOPaint as before (#4491 part 3).
