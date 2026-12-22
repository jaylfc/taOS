### Added
- Chats can now go ahead of long background jobs on a local Strata engine. A
  request to the taOS LLM gateway (`/api/llm/v1/chat/completions`, also the
  `/v1/chat/completions` address agents use) that carries
  `X-Strata-Priority: interactive` is now passed on to Strata with that
  header, for streaming and non-streaming answers alike. Before, the gateway
  dropped it and a person's chat waited behind build jobs.
- Strata's log now shows who asked: the gateway sends `X-Client` with the
  agent, node or user id it authenticated. A name sent by the caller is ignored.
- Upgrade: add `engine: strata` to the Strata entry under `backends:` in the
  controller config (`PUT /api/config`, or edit `config.yaml` and restart).
  Without it nothing changes. Remove the line to roll back.
- The mark is removed when the provider's URL is changed through the API, or
  when the provider is edited in the Providers app. Add it again afterwards.
- Neither header is sent to any other backend or cloud provider, also not after
  a failover.
- Known limitation: any caller allowed to use the model may ask for
  `interactive`; there is no separate permission for it yet. Embeddings, images
  and speech are not covered.
