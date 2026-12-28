### Fixed

- GPU queue: a comfy-ctl engine's configured `gpu` is now a hard constraint. With placement left
  `any`, ComfyUI starts on its configured card instead of a free card the container cannot see,
  and a placement that excludes it fails at once with a plain reason naming both cards.
