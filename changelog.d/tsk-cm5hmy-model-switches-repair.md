### Fixed

- Model uses are now noted where they come from, not only from the registry id: the LLM gateway passes the agent's name, a coding session notes the model for every agent linked to it (or with no agents when none is), and a review step notes its model. A deployed agent's name resolves to its owner, `user:`/`node:`/`local` principals note nothing, and one write per minute per owner, model and agent is kept in memory before any read. The switch and the use tables moved to `tinyagentos/activity/model_switches.py`, and a model is shown until its owner switches it off.
