from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    import httpx

    from tinyagentos.knowledge_categories import CategoryEngine
    from tinyagentos.knowledge_store import KnowledgeStore
    from tinyagentos.notifications import NotificationStore

# Import readability for extraction
import html as _html_mod
from readability import Document
from tinyagentos.notification_recipient import existing_person_or_admin, owner_for_agent

logger = logging.getLogger(__name__)

# Quality threshold: minimum chars for readability extraction to count as success
_MIN_CONTENT_CHARS = 100

# Article fetches must not reach loopback / link-local / private hosts (SSRF).
# We reuse the browser proxy's validated guard and walk redirects manually so a
# 3xx to an internal address cannot smuggle past the front-door check.
_MAX_ARTICLE_REDIRECTS = 5

# Limit concurrent background ingest tasks to prevent resource exhaustion.
_INGEST_SEMAPHORE_SLOTS = 5

# Per-source default monitor config
_DEFAULT_MONITOR: dict[str, dict] = {
    "reddit":  {"frequency": 3600,  "decay_rate": 1.5, "stop_after_days": 30,  "pinned": False, "last_poll": 0, "current_interval": 3600},
    "x":       {"frequency": 1800,  "decay_rate": 2.0, "stop_after_days": 14,  "pinned": False, "last_poll": 0, "current_interval": 1800},
    "github":  {"frequency": 21600, "decay_rate": 1.5, "stop_after_days": 60,  "pinned": False, "last_poll": 0, "current_interval": 21600},
    "youtube": {"frequency": 86400, "decay_rate": 2.0, "stop_after_days": 30,  "pinned": False, "last_poll": 0, "current_interval": 86400},
    "article": {"frequency": 86400, "decay_rate": 2.0, "stop_after_days": 14,  "pinned": False, "last_poll": 0, "current_interval": 86400},
    "file":    {"frequency": 0,     "decay_rate": 1.0, "stop_after_days": 0,   "pinned": False, "last_poll": 0, "current_interval": 0},
    "manual":  {"frequency": 0,     "decay_rate": 1.0, "stop_after_days": 0,   "pinned": False, "last_poll": 0, "current_interval": 0},
}

_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")


def _chunk_text(text: str, max_chars: int = 2000, overlap_chars: int = 200) -> list[str]:
    """Split *text* into chunks at sentence boundaries with overlap.

    Sentences are split on ``.`` / ``!`` / ``?`` followed by whitespace.
    Chunks accumulate complete sentences until *max_chars* is reached, then
    the last sentence(s) that fit within *overlap_chars* are prepended to the
    next chunk so context is preserved across boundaries.

    Falls back to a sliding character window (with overlap) when no sentence
    boundaries are present.  Text shorter than *max_chars* is returned as a
    single chunk.
    """
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    sentences = [s.strip() for s in _SENTENCE_END_RE.split(text) if s.strip()]

    if not sentences:
        step = max(1, max_chars - overlap_chars)
        return [text[i : i + max_chars] for i in range(0, len(text), step)]

    chunks: list[str] = []
    current: list[str] = []

    for sent in sentences:
        if current and len(" ".join(current)) + 1 + len(sent) > max_chars:
            chunks.append(" ".join(current))
            overlap: list[str] = []
            for s in reversed(current):
                trial = " ".join([*overlap, s]) if overlap else s
                if len(trial) <= overlap_chars:
                    overlap.insert(0, s)
                else:
                    break
            current = overlap
        current.append(sent)

    if current:
        chunks.append(" ".join(current))

    return chunks


def resolve_source_type(url: str) -> str:
    """Identify the content platform from a URL.

    Returns one of: reddit, youtube, x, github, article.

    Matching keys off the URL *hostname* (exact or a subdomain of the
    platform) so a platform name appearing in a query string or a foreign
    path cannot spoof a different source type.
    """
    hostname = (urlsplit(url).hostname or "").lower()
    if hostname == "reddit.com" or hostname.endswith(".reddit.com"):
        return "reddit"
    if hostname == "youtube.com" or hostname.endswith(".youtube.com") or hostname == "youtu.be":
        return "youtube"
    if (
        hostname == "x.com"
        or hostname.endswith(".x.com")
        or hostname == "twitter.com"
        or hostname.endswith(".twitter.com")
    ):
        return "x"
    if hostname == "github.com" or hostname == "www.github.com":
        return "github"
    return "article"


def _extract_text_readability(html: str) -> str:
    """Extract readable text from HTML using readability-lxml.
    
    Uses readability-lxml when available; falls back to simple tag-stripping.
    Handles HTML entities properly.
    """
    try:
        doc = Document(html)
        content = doc.summary()
        # Strip remaining HTML from readability output
        text = re.sub(r"<[^>]+>", " ", content)
        text = re.sub(r"\s+", " ", text).strip()
        return _html_mod.unescape(text)
    except ImportError:
        logger.debug("readability-lxml not installed — using simple extractor")
    except Exception:
        logger.warning("readability extraction failed", exc_info=True)

    # Fallback: simple tag-stripping
    cleaned = re.sub(
        r"<(script|style)[^>]*>.*?</(script|style)>", "", html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    text = re.sub(r"<[^>]+>", " ", cleaned)
    text = re.sub(r"\s+", " ", text).strip()
    return _html_mod.unescape(text)


class IngestPipeline:
    """Async pipeline that downloads, summarises, embeds, and stores content.

    Call ``submit()`` to create a pending item and return its id immediately.
    Call ``run(item_id)`` to execute the pipeline synchronously (useful in
    tests or when the caller wants to await completion). In production, use
    ``submit_background(url, ...)`` which fires ``run()`` as an asyncio task.
    """

    def __init__(
        self,
        store: "KnowledgeStore",
        http_client: "httpx.AsyncClient",
        notifications: "NotificationStore",
        category_engine: "CategoryEngine",
        qmd_base_url: str = "", llm_base_url: str = "",
        max_concurrent: int = _INGEST_SEMAPHORE_SLOTS,
        fetch_client: "httpx.AsyncClient | None" = None, config=None, registry=None, auth=None,
    ) -> None:
        """`http_client` talks to our own services (the LLM backend, qmd), so
        it must stay unguarded — they live on loopback. Article URLs are
        user-supplied and are fetched with `fetch_client` instead, which
        defaults to a fresh SSRF-pinned client per download; pass one only if
        it is guarded too. If the object passed in is an `httpx.AsyncClient`,
        this is enforced at fetch time — it must carry the
        `SsrfGuardedAsyncTransport`, or a `TypeError` is raised. Test doubles
        that are not `httpx.AsyncClient` (mocks, fakes) are exempt.
        """
        self._store = store
        self._http_client = http_client
        self._fetch_client = fetch_client
        self._notifications = notifications
        self._category_engine = category_engine
        self._qmd_base_url = qmd_base_url
        self._llm_base_url = llm_base_url
        self._config, self._registry, self._auth = config, registry, auth
        if max_concurrent < 1:
            raise ValueError(f"max_concurrent must be >= 1, got {max_concurrent}")
        self._semaphore = asyncio.Semaphore(max_concurrent)

    async def submit(
        self,
        url: str,
        title: str = "",
        text: str = "",
        categories: list[str] | None = None,
        source: str = "unknown",
        user_id: str = "",
    ) -> str:
        """Create a pending KnowledgeItem and return its id.

        Does not start the pipeline. Call ``run(item_id)`` or
        ``submit_background(...)`` to actually process the item.
        """
        source_type = resolve_source_type(url)
        monitor_config = dict(_DEFAULT_MONITOR.get(source_type, _DEFAULT_MONITOR["article"]))
        item_id = await self._store.add_item(
            source_type=source_type,
            source_url=url,
            title=title or url,
            author="",
            content=text,
            summary="",
            categories=categories or [],
            tags=[],
            metadata={"ingest_source": source},
            status="pending",
            monitor=monitor_config,
            user_id=user_id,
        )
        return item_id

    async def submit_background(
        self,
        url: str,
        title: str = "",
        text: str = "",
        categories: list[str] | None = None,
        source: str = "unknown",
        user_id: str = "",
    ) -> str:
        """Submit and immediately fire ``run()`` as a background asyncio task."""
        item_id = await self.submit(url=url, title=title, text=text, categories=categories, source=source, user_id=user_id)
        asyncio.create_task(self._run_safe(item_id))
        return item_id

    async def _run_safe(self, item_id: str) -> None:
        """Wrapper that enforces backpressure and catches all exceptions."""
        async with self._semaphore:
            try:
                await self.run(item_id)
            except Exception as exc:
                logger.exception("IngestPipeline background task failed for %s: %s", item_id, exc)
                await self._store.update_status(item_id, "error")

    async def run(self, item_id: str) -> None:
        """Execute all pipeline steps for an existing pending item."""
        item = await self._store.get_item(item_id)
        if item is None:
            logger.error("IngestPipeline.run: item %s not found", item_id)
            return

        await self._store.update_status(item_id, "processing")

        try:
            # Step 1: download content if not already provided
            content = item["content"]
            title = item["title"] if item["title"] != item["source_url"] else ""
            author = item["author"]
            metadata = dict(item["metadata"])

            if not content:
                content, title, author, metadata = await self._download(
                    item["source_type"], item["source_url"], title, metadata
                )

            # Step 2: categorise
            categories = item["categories"] or []
            category_error = None
            if not categories:
                try:
                    categories = await self._category_engine.categorise(
                        source_type=item["source_type"],
                        source_url=item["source_url"],
                        title=title or item["source_url"],
                        summary="",
                        metadata=metadata,
                    )
                except Exception as exc:
                    category_error = str(exc)
                    logger.warning("Category LLM call failed for %s: %s", item_id, exc)
                    categories = []

            # Step 3: summarise via LLM (best-effort, non-fatal)
            summary = ""
            llm_error = None
            try:
                summary = await self._summarise(title, content)
            except Exception as exc:
                llm_error = str(exc)
                logger.warning("Summarise LLM call failed for %s: %s", item_id, exc)

            # Step 4: embed via QMD (best-effort, non-fatal)
            embed_failures = await self._embed(item_id, title, content)

            # Step 5: write final data
            if llm_error:
                metadata["llm_summarise_error"] = llm_error
            if category_error:
                metadata["llm_category_error"] = category_error

            await self._store.update_item(
                item_id,
                title=title or item["source_url"],
                author=author,
                content=content,
                summary=summary,
                categories=categories,
                metadata=metadata,
            )
            if embed_failures or llm_error or category_error:
                await self._store.update_status(item_id, "partial")
            else:
                await self._store.update_status(item_id, "ready")

            # Step 6: notify subscribed agents
            await self._notify(item_id, title, categories)

        except Exception as exc:
            logger.exception("IngestPipeline.run failed for %s: %s", item_id, exc)
            await self._store.update_status(item_id, "error")

    # ------------------------------------------------------------------
    # Download step
    # ------------------------------------------------------------------

    async def _download(
        self, source_type: str, url: str, title: str, metadata: dict
    ) -> tuple[str, str, str, dict]:
        """Download content from the source. Returns (content, title, author, metadata).

        Currently implements article download via HTTP + readability extraction.
        Other source types return empty content so the pipeline can still proceed
        with whatever the caller provided (or mark the item as needing a platform
        adapter that will be added in later build steps).
        """
        if source_type == "article":
            return await self._download_article(url, title, metadata)
        if source_type == "reddit":
            from tinyagentos.knowledge_fetchers.reddit import (
                extract_metadata,
                fetch_thread,
                flatten_to_text,
            )
            post, comments = await fetch_thread(url, self._http_client)
            content = flatten_to_text(post, comments)
            new_meta = extract_metadata(post)
            metadata.update(new_meta)
            return content, post.title, post.author, metadata
        if source_type == "youtube":
            from tinyagentos.knowledge_fetchers.youtube import fetch
            result = await fetch(url)
            metadata.update(result.get("metadata", {}))
            return (
                result.get("content", ""),
                result.get("title", title),
                result.get("author", ""),
                metadata,
            )
        if source_type == "github":
            from tinyagentos.knowledge_fetchers.github import (
                extract_metadata as gh_meta,
            )
            from tinyagentos.knowledge_fetchers.github import (
                fetch_issue,
                fetch_releases,
                fetch_repo,
                parse_github_url,
            )
            owner, repo, content_type, number = parse_github_url(url)
            if content_type == "issue" or content_type == "pull":
                data = await fetch_issue(owner, repo, number, None, self._http_client)
                metadata.update(gh_meta(data, content_type))
                body = data.get("body", "")
                comments = "\n\n".join(c.get("body", "") for c in data.get("comments", []))
                return f"{body}\n\n---\n\n{comments}", data.get("title", title), data.get("author", ""), metadata
            elif content_type == "releases":
                releases = await fetch_releases(owner, repo, None, self._http_client)
                if releases:
                    r = releases[0]
                    metadata.update(gh_meta(r, "release"))
                    return r.get("body", ""), r.get("name", title), r.get("author", ""), metadata
            else:
                data = await fetch_repo(owner, repo, None, self._http_client)
                metadata.update(gh_meta(data, "repo"))
                return data.get("readme_content", ""), data.get("name", title), f"{owner}", metadata
        if source_type == "x":
            from tinyagentos.knowledge_fetchers.x import (
                extract_metadata as x_meta,
            )
            from tinyagentos.knowledge_fetchers.x import (
                fetch_tweet_ytdlp,
            )
            tweet = await fetch_tweet_ytdlp(url)
            if tweet:
                metadata.update(x_meta(tweet))
                return tweet.get("text", ""), title, tweet.get("author", ""), metadata
            return "", title, "", metadata
        return "", title, "", metadata

    async def _download_article(
        self, url: str, title: str, metadata: dict
    ) -> tuple[str, str, str, dict]:
        """Fetch an article URL and extract readable text.

        SSRF-guarded: the initial URL and every redirect hop are validated
        against the loopback / link-local / private-range blocklist before the
        request is issued, so an attacker-supplied URL (or a public URL that
        302-redirects inward) cannot make the host fetch internal services.
        The fetch itself goes through an SSRF-pinned client, so the address
        that passed the blocklist is the address the socket is opened to.
        """
        from contextlib import nullcontext
        from urllib.parse import urljoin

        import httpx

        from tinyagentos.routes.desktop_browser.ssrf import (
            SsrfBlockedError,
            SsrfGuardedAsyncTransport,
            guarded_async_client,
            validate_url_or_raise,
        )

        # A caller-supplied fetch_client that IS an httpx.AsyncClient must
        # carry the SSRF-pinned transport, or the guard is silently bypassed
        # for every article fetch through this pipeline (e.g. a shared
        # app-wide client handed in by mistake). Test doubles that are not
        # httpx.AsyncClient at all (mocks, fakes) pass through unchanged.
        if self._fetch_client is not None and isinstance(self._fetch_client, httpx.AsyncClient):
            if not isinstance(
                getattr(self._fetch_client, "_transport", None), SsrfGuardedAsyncTransport
            ):
                raise TypeError("fetch_client must be built by guarded_async_client")

        client_cm = (
            nullcontext(self._fetch_client)
            if self._fetch_client is not None
            else guarded_async_client()
        )
        current_url = url
        resp = None
        async with client_cm as http:
            for _hop in range(_MAX_ARTICLE_REDIRECTS + 1):
                validate_url_or_raise(current_url)  # raises SsrfBlockedError
                resp = await http.get(
                    current_url, timeout=30, follow_redirects=False
                )
                if resp.is_redirect and resp.headers.get("location"):
                    current_url = urljoin(current_url, resp.headers["location"])
                    continue
                break
            else:
                raise SsrfBlockedError(f"too many redirects fetching {url!r}")

        resp.raise_for_status()
        from tinyagentos.web_fetch import stream_text_response
        _, _, html_bytes = await stream_text_response(resp)
        html = html_bytes.decode("utf-8", errors="replace")
        content = _extract_text_readability(html)
        if len(content) < _MIN_CONTENT_CHARS:
            logger.warning("Readability extraction returned short content for %s (%d chars)", url, len(content))
            # Screenshot fallback would go here in Phase 2
        # Try to extract title from <title> tag if not provided
        if not title:
            m = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
            if m:
                title = _html_mod.unescape(m.group(1)).strip()
        return content, title, "", metadata

    # ------------------------------------------------------------------
    # Summarise step
    # ------------------------------------------------------------------

    async def _summarise(self, title: str, content: str) -> str:
        """Request a 2-3 sentence summary from the LLM. Returns empty string on failure."""
        if not self._llm_base_url or not content:
            return ""
        truncated = content[:4000]  # stay within typical context limits
        prompt = (
            f"Summarise the following content in 2-3 sentences. "
            f"Be specific about what the content covers and who it is useful for.\n\n"
            f"Title: {title}\n\nContent:\n{truncated}"
        )
        resp = await self._http_client.post(
            f"{self._llm_base_url}/v1/chat/completions",
            json={
                "model": "default",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 150,
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices", [])
        if choices:
            return choices[0].get("message", {}).get("content", "").strip()
        return ""

    # ------------------------------------------------------------------
    # Embed step
    # ------------------------------------------------------------------

    async def _embed(self, item_id: str, title: str, content: str) -> int:
        """Send content to QMD for vector embedding into the 'knowledge' collection.

        Returns the failed chunks, plus 1 when the old chunks were not cleared.
        """
        if not self._qmd_base_url or not content:
            return 0
        chunks = _chunk_text(f"{title}\n\n{content}", max_chars=2000, overlap_chars=200)
        # Delete old chunks for this item before inserting new ones so that
        # re-embedding (e.g. after an update or algorithm change) does not leave
        # orphaned chunks from a previous run.
        failures = 1  # stays 1 when the delete never answers
        try:
            resp = await self._http_client.post(
                f"{self._qmd_base_url}/delete-chunk",
                json={
                    "collection": "knowledge",
                    "path": f"knowledge/{item_id}",
                },
                timeout=30,
            )
            failures = int(resp.status_code not in (*range(200, 300), 404))  # 404: no endpoint
            if not (200 <= resp.status_code < 300):
                logger.warning("QMD delete-chunk failed for item %s: %s", item_id, resp.status_code)
        except Exception as exc:
            logger.warning("QMD delete-chunk failed for item %s: %s", item_id, exc)
        for seq, chunk in enumerate(chunks):
            try:
                resp = await self._http_client.post(
                    f"{self._qmd_base_url}/ingest",
                    json={
                        "collection": "knowledge",
                        "path": f"knowledge/{item_id}/chunk_{seq}",
                        "title": title,
                        "body": chunk,
                    },
                    timeout=60,
                )
                resp.raise_for_status()
            except Exception as exc:
                failures += 1
                logger.warning("QMD embed failed for item %s chunk %d: %s", item_id, seq, exc)
        return failures

    # ------------------------------------------------------------------
    # Notify step
    # ------------------------------------------------------------------

    async def _notify(self, item_id: str, title: str, categories: list[str]) -> None:
        """Tell the person the item belongs to, once per subscribed agent of theirs."""
        if (item := await self._store.get_item(item_id)) is None:  # deleted meanwhile: nobody is told
            return
        person = existing_person_or_admin(item.get("user_id"), self._auth)
        by_agent: dict[str, list[dict]] = {}  # an agent can subscribe to several of the item's categories
        for sub in await self._store.subscribers_for_categories(categories):
            by_agent.setdefault((sub["agent_name"] or "").strip(), []).append(sub)
        for heading, message in [
            (f"New knowledge item for {agent}: {title}",
             f"Item {item_id} matches subscribed category {', '.join(repr(s['category']) for s in subs)}. "
             f"auto_ingest={any(s['auto_ingest'] for s in subs)}")
            for agent, subs in by_agent.items()
            if person == await owner_for_agent(agent, config=self._config, registry=self._registry, auth=self._auth)
        ] or [(f"New knowledge item: {title}", f"Item {item_id} is ready. Categories: {', '.join(categories) or 'none'}")]:
            await self._notifications.emit_event("knowledge.item.ready", title=heading, message=message, user_id=person)
