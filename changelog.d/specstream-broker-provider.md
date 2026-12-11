### Added

- Secrets Broker: SpecStream (web search and page extract) joins the curated provider registry, keyed by `SPECSTREAM_API_KEY` with bearer auth, plus a thin `broker/clients/specstream.py` client. With no key set the client refuses instead of calling out.
