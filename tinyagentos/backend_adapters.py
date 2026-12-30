from __future__ import annotations

import time
from abc import ABC, abstractmethod

import httpx


def _describe_health_error(exc: Exception, url: str) -> str:
    """Human-readable reason a health probe against *url* failed.

    Every adapter below used to swallow the real exception and report a
    bare ``{"status": "error"}`` — the Providers "Test" button then had
    nothing to show but a hardcoded "unknown error" (#1614). This gives
    each caught exception a specific, actionable description instead.
    """
    if isinstance(exc, httpx.ConnectError):
        return f"Connection refused connecting to {url} — is the service running?"
    if isinstance(exc, httpx.ConnectTimeout):
        return f"Connection to {url} timed out"
    if isinstance(exc, httpx.TimeoutException):
        return f"{url} did not respond in time"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{url} returned HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return f"could not reach {url}: {exc}"
    return str(exc) or repr(exc)


class BackendAdapter(ABC):
    @abstractmethod
    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        ...


class OllamaCompatAdapter(BackendAdapter):
    """Adapter for Ollama-compatible APIs (rkllama, hailo-ollama, ollama).

    Uses GET /api/tags to list models and check health.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        try:
            resp = await client.get(f"{url.rstrip('/')}/api/tags", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            resp.raise_for_status()
            data = resp.json()
            models = [
                {"name": m.get("name", ""), "size_mb": m.get("size", 0) // 1_000_000}
                for m in data.get("models", [])
            ]
            return {"status": "ok", "response_ms": elapsed_ms, "models": models}
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, url),
            }


class StableDiffusionCppAdapter(BackendAdapter):
    """Adapter for leejet/stable-diffusion.cpp sd-server.

    sd-server exposes an A1111-compatible /sdapi/v1/txt2img endpoint and no
    /health or /v1/models. We probe /sdapi/v1/options and /sdapi/v1/sd-models
    to confirm it's alive and list loaded weights.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        base = url.rstrip("/")
        try:
            # Probe /sdapi/v1/options — responds even with no model loaded.
            resp = await client.get(f"{base}/sdapi/v1/options", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            resp.raise_for_status()
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, base),
            }

        # Server is alive — fetch model list best-effort; empty list is fine.
        models = []
        try:
            mr = await client.get(f"{base}/sdapi/v1/sd-models", timeout=10)
            if mr.status_code == 200:
                data = mr.json()
                models = [
                    {"name": m.get("title", m.get("model_name", "")), "size_mb": 0}
                    for m in (data if isinstance(data, list) else [])
                ]
        except Exception:
            pass

        return {"status": "ok", "response_ms": elapsed_ms, "models": models}


class IOPaintAdapter(BackendAdapter):
    """Adapter for IOPaint (https://github.com/Sanster/IOPaint), the
    lama-cleaner successor used as the self-hosted image-editing backend.

    IOPaint has no /health route; GET /api/v1/server-config responds once the
    server is up and reports the enabled plugins. There is no "model list" in
    the catalog sense (the LaMa erase model + plugins are server-fixed), so we
    surface the loaded model name as a single entry for visibility.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        base = url.rstrip("/")
        try:
            resp = await client.get(f"{base}/api/v1/server-config", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            resp.raise_for_status()
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, base),
            }

        models = []
        try:
            mr = await client.get(f"{base}/api/v1/model", timeout=10)
            if mr.status_code == 200:
                data = mr.json()
                name = data.get("name") if isinstance(data, dict) else None
                if name:
                    models = [{"name": name, "size_mb": 0}]
        except Exception:
            pass

        return {"status": "ok", "response_ms": elapsed_ms, "models": models}


# What each image-edit service operation proves the service can do
# (#4491 part 3). /v1/models lists a model only when its weights are
# really on disk (the erase model is the part-1 exception: it is
# always listed, its weights downloading on first use), so an op in
# the listing is evidence the capability can be served right now.
_IMAGE_EDIT_OP_CAPABILITIES = {
    "inpaint": "image-editing",
    "remove-bg": "background-removal",
    "upscale": "upscale",
}


class ImageEditAdapter(BackendAdapter):
    """Adapter for the taOS image-edit service (services/image-edit, #4491),
    the maintained successor to IOPaint as the fast image-editing backend.

    ``GET /health`` answers once the service is up; ``GET /v1/models`` is
    the adapter contract from part 1: the models it can run, with op,
    licence and licence class. Models are surfaced by their stable id.

    The result also carries ``capabilities`` derived from the probed
    models' ops when the models probe succeeded: the catalog names
    background-removal / upscale for an image-edit backend only when
    the service it probed actually lists the model, so an older
    service (erase only) is never advertised for work it cannot do.
    When the models probe fails there is no ``capabilities`` key and
    the catalog falls back to its static per-type map.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        base = url.rstrip("/")
        try:
            resp = await client.get(f"{base}/health", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            resp.raise_for_status()
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, base),
            }

        models = []
        capabilities = None
        try:
            mr = await client.get(f"{base}/v1/models", timeout=10)
            if mr.status_code == 200:
                data = mr.json()
                entries = data.get("models") if isinstance(data, dict) else None
                if isinstance(entries, list):
                    models = [
                        {"name": m.get("id") or m.get("name", ""), "size_mb": 0}
                        for m in entries
                        if isinstance(m, dict) and (m.get("id") or m.get("name"))
                    ]
                    if entries:
                        capabilities = sorted(
                            {
                                _IMAGE_EDIT_OP_CAPABILITIES[m["op"]]
                                for m in entries
                                if isinstance(m, dict)
                                and m.get("op") in _IMAGE_EDIT_OP_CAPABILITIES
                            }
                        )
        except Exception:
            pass

        result = {"status": "ok", "response_ms": elapsed_ms, "models": models}
        if capabilities is not None:
            result["capabilities"] = capabilities
        return result


class OpenAICompatAdapter(BackendAdapter):
    """Adapter for OpenAI-compatible APIs (llama.cpp, vLLM).

    Uses GET /health for status, GET /v1/models for model list.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        base = url.rstrip("/")
        try:
            resp = await client.get(f"{base}/health", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            resp.raise_for_status()
            models = []
            try:
                model_resp = await client.get(f"{base}/v1/models", timeout=10)
                if model_resp.status_code == 200:
                    models = [
                        {"name": m.get("id", ""), "size_mb": 0}
                        for m in model_resp.json().get("data", [])
                    ]
            except Exception:
                pass
            return {"status": "ok", "response_ms": elapsed_ms, "models": models}
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, base),
            }


class LMStudioAdapter(BackendAdapter):
    """Adapter for LM Studio's OpenAI-compatible local server.

    LM Studio serves an OpenAI-compatible API on :1234 with no /health
    endpoint. We probe GET /v1/models directly: a 200 means the server
    is up and we get the model list in one shot. Controller-configured
    backends reach health() with the stored URL as-is, and http://host:1234/v1
    is the form LM Studio shows users, so a trailing /v1 is stripped first.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        base = url.rstrip("/").removesuffix("/v1")
        try:
            resp = await client.get(f"{base}/v1/models", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            resp.raise_for_status()
            models = [
                {"name": m.get("id", ""), "size_mb": 0}
                for m in resp.json().get("data", [])
            ]
            return {"status": "ok", "response_ms": elapsed_ms, "models": models}
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, base),
            }


class CloudAPIAdapter(BackendAdapter):
    """Adapter for hosted cloud AI APIs (OpenAI, Anthropic, OpenRouter, Kilo).

    Cloud APIs have no /health endpoint. We probe GET /models without auth:
    - 2xx  = online (public model list)
    - 401/403 = online (API is responding, just needs a key)
    - anything else = error

    ``url`` must include the versioned path prefix (e.g. ``https://api.openai.com/v1``).
    The wizard pre-fills correct URLs from ``DEFAULT_URLS``; bare base URLs will 404.
    """

    async def health(self, client: httpx.AsyncClient, url: str) -> dict:
        start = time.monotonic()
        base = url.rstrip("/")
        try:
            resp = await client.get(f"{base}/models", timeout=10)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            if resp.status_code in (200, 401, 403):
                models = []
                if resp.status_code == 200:
                    try:
                        models = [
                            {"name": m.get("id", ""), "size_mb": 0}
                            for m in resp.json().get("data", [])
                        ]
                    except Exception:
                        pass
                return {"status": "ok", "response_ms": elapsed_ms, "models": models}
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": f"{base}/models returned HTTP {resp.status_code}",
            }
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return {
                "status": "error",
                "response_ms": elapsed_ms,
                "models": [],
                "error": _describe_health_error(exc, base),
            }


# Type aliases for backwards compatibility with tests
RkLlamaAdapter = OllamaCompatAdapter
OllamaAdapter = OllamaCompatAdapter
LlamaCppAdapter = OpenAICompatAdapter
VllmAdapter = OpenAICompatAdapter

ExoAdapter = OpenAICompatAdapter  # Exo exposes OpenAI-compatible API

_ADAPTERS: dict[str, BackendAdapter] = {
    "rkllama": OllamaCompatAdapter(),
    "hailo-ollama": OllamaCompatAdapter(),
    "ollama": OllamaCompatAdapter(),
    "llama-cpp": OpenAICompatAdapter(),
    "llama-swap": OpenAICompatAdapter(),
    "vllm": OpenAICompatAdapter(),
    "exo": OpenAICompatAdapter(),
    "mlx": OpenAICompatAdapter(),
    "openai": CloudAPIAdapter(),
    "anthropic": CloudAPIAdapter(),
    "openrouter": CloudAPIAdapter(),
    "kilocode": CloudAPIAdapter(),
    "deepseek": CloudAPIAdapter(),
    "nous": CloudAPIAdapter(),
    "openai-compatible": CloudAPIAdapter(),
    "lmstudio": LMStudioAdapter(),
    "sd-cpp": StableDiffusionCppAdapter(),
    "iopaint": IOPaintAdapter(),
    "image-edit": ImageEditAdapter(),
    # flux-fill is served behind an A1111-compatible image server in practice;
    # reuse the sd-cpp probe shape (it answers /sdapi/v1/options).
    "flux-fill": StableDiffusionCppAdapter(),
}


def get_adapter(backend_type: str) -> BackendAdapter:
    adapter = _ADAPTERS.get(backend_type)
    if not adapter:
        raise ValueError(f"Unknown backend type: '{backend_type}'")
    return adapter


async def check_backend_health(client: httpx.AsyncClient, backend: dict) -> dict:
    """Health-check a single backend, never raising.

    A misconfigured backend (unknown type, missing url, adapter that
    raises) must not be allowed to take down the entire /api/backends
    response. Return a structured error envelope so the caller can
    aggregate and the UI can show the bad entry as offline with a
    reason rather than 500-ing the whole endpoint.
    """
    backend_type = backend.get("type", "")
    try:
        adapter = get_adapter(backend_type)
    except ValueError as exc:
        return {
            "healthy": False,
            "status": "unsupported",
            "error": str(exc),
            "name": backend.get("name", ""),
            "type": backend_type,
            "priority": backend.get("priority", 99),
            "models": [],
        }
    try:
        result = await adapter.health(client, backend["url"])
    except Exception as exc:  # noqa: BLE001 — adapter integrity is best-effort
        return {
            "healthy": False,
            "status": "error",
            "error": str(exc),
            "name": backend.get("name", ""),
            "type": backend_type,
            "priority": backend.get("priority", 99),
            "models": [],
        }
    return {**result, "name": backend.get("name", ""), "type": backend_type, "priority": backend.get("priority", 99)}
