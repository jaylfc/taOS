#!/bin/bash
set -euo pipefail
log() { echo "[$(date -u +%H:%M:%S)] oas-install: $*"; }
AGENT_NAME="${TAOS_AGENT_NAME:?}"; LLM_KEY="${LITELLM_API_KEY:?}"
BRIDGE_URL="${TAOS_BRIDGE_URL:?}"; LOCAL_TOKEN="${TAOS_LOCAL_TOKEN:?}"
MODEL="${TAOS_MODEL:-kilo-auto/free}"
log "pip install openai-agents + deps"
pip3 install --break-system-packages --quiet openai-agents httpx 2>&1 | tail -3
mkdir -p /opt/taos
cat > /opt/taos/taos-openai-agents-sdk-bridge.py <<'BRIDGE_EOF'
#!/usr/bin/env python3
"""taOS-openai-agents-sdk bridge with explicit OpenAI client (LiteLLM)."""
from __future__ import annotations
import asyncio, json, logging, os, signal
from concurrent.futures import ThreadPoolExecutor
import httpx
logging.basicConfig(level=logging.INFO, format="%(asctime)s [oas-bridge] %(message)s")
for _name in ("httpx", "httpcore"):  # they write the full address of every request
    logging.getLogger(_name).setLevel(logging.WARNING)
log = logging.getLogger("oas-bridge")
BRIDGE_URL=os.environ["TAOS_BRIDGE_URL"]; AGENT_NAME=os.environ["TAOS_AGENT_NAME"]
LOCAL_TOKEN=os.environ["TAOS_LOCAL_TOKEN"]; MODEL=os.environ.get("TAOS_MODEL","kilo-auto/free")
MAX_RETRIES = 3
_pool=ThreadPoolExecutor(max_workers=2)
_SYSTEM_INSTRUCTIONS = (
    f"You are {AGENT_NAME}, an agent running inside the "
    "OpenAI Agents SDK framework on taOS. If asked what "
    "framework you run on, say OpenAI Agents SDK. The "
    "model weights routed through taOS's LiteLLM proxy "
    "are an implementation detail — don't describe "
    "yourself as Claude/GPT/etc."
)

def _render_context(ctx):
    if not ctx:
        return ""
    lines = []
    for m in ctx:
        who = m.get("author_id") or "?"
        lines.append(f"{who}: {m.get('content','')}")
    return "\n".join(lines)

def _render_attachments(atts):
    if not atts:
        return ""
    parts = []
    for a in atts:
        size_kb = max(1, int(a.get("size", 0) / 1024))
        parts.append(f"{a.get('filename','file')} ({a.get('mime_type','?')}, {size_kb} KB)")
    return "User attached: " + ", ".join(parts)

def _suppress(reply, force):
    if force:
        return reply
    stripped = (reply or "").strip().lower().strip(".!,;:")
    return None if stripped == "no_response" else reply

async def _thinking(c: httpx.AsyncClient, ch_id, state: str, *,
                   phase: str | None = None, detail: str | None = None) -> None:
    if not ch_id:
        return
    body = {"slug": AGENT_NAME, "state": state}
    if phase is not None:
        body["phase"] = phase
    if detail is not None:
        body["detail"] = detail
    try:
        await c.post(
            f"{BRIDGE_URL}/api/chat/channels/{ch_id}/thinking",
            json=body,
            headers={"Authorization": f"Bearer {LOCAL_TOKEN}"},
            timeout=5,
        )
    except Exception:
        pass  # best-effort; never block a reply on an indicator

def _build(force):
    from openai import AsyncOpenAI
    from agents import Agent, OpenAIChatCompletionsModel, set_tracing_disabled
    set_tracing_disabled(True)
    client = AsyncOpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])
    rule = (" You were directly addressed, reply normally."
            if force else
            " If this message isn't for you, reply with exactly NO_RESPONSE.")
    return Agent(name=AGENT_NAME,
                 instructions=(_SYSTEM_INSTRUCTIONS + rule),
                 model=OpenAIChatCompletionsModel(model=MODEL, openai_client=client))

def _run(text, force):
    try:
        from agents import Runner
        a = _build(force); r = Runner.run_sync(a, text)
        return str(r.final_output)
    except Exception as e: return f"[openai-agents error: {e}]"
async def fetch_boot(c):
    r=await c.get(f"{BRIDGE_URL}/api/openclaw/bootstrap?agent={AGENT_NAME}", headers={"Authorization":f"Bearer {LOCAL_TOKEN}"}, timeout=30)
    r.raise_for_status(); return r.json()
async def post_reply(c, u, t, mid, tid, txt, cid=None):
    body = {"kind":"final","id":mid,"trace_id":tid,"content":txt}
    if cid: body["channel_id"] = cid
    headers = {"Authorization": f"Bearer {t}"}
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = await c.post(u, json=body, headers=headers, timeout=30)
            if 200 <= resp.status_code < 300:
                return True
            if resp.status_code in (429,) or 500 <= resp.status_code < 600:
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(1.0 * attempt)
                    continue
            log.warning("reply POST %s: %s", resp.status_code, resp.text[:300])
            return False
        except httpx.TransportError as e:
            if attempt < MAX_RETRIES:
                await asyncio.sleep(1.0 * attempt)
                continue
            log.warning("reply POST failed: %s", e)
            return False
        except Exception as e:
            log.warning("reply POST failed: %s", e)
            return False
async def handle(c, evt, ch):
    mid = evt.get("id",""); tid = evt.get("trace_id", mid); text = evt.get("text","")
    force = bool(evt.get("force_respond"))
    ctx = _render_context(evt.get("context") or [])
    attach_line = _render_attachments(evt.get("attachments") or [])
    base = (f"Recent conversation:\n{ctx}\n\nCurrent: {text}") if ctx else text
    full = f"{base}\n{attach_line}" if attach_line else base
    cid = evt.get("channel_id")
    log.debug("user_message id=%s text len=%d force=%s", mid, len(text), force)
    await _thinking(c, cid, "start")
    try:
        reply = await asyncio.get_running_loop().run_in_executor(_pool, _run, full, force)
    finally:
        await _thinking(c, cid, "end")
    final = _suppress(reply, force)
    if final is None: return
    await post_reply(c, ch["reply_url"], ch["auth_bearer"], mid, tid, final, cid)
async def sse(c, ch, stop):
    while not stop.is_set():
        try:
            async with c.stream("GET", ch["events_url"], headers={"Authorization":f"Bearer {ch['auth_bearer']}","Accept":"text/event-stream"}, timeout=None) as r:
                if r.status_code != 200: await asyncio.sleep(2); continue
                t,d="",""
                async for raw in r.aiter_lines():
                    if stop.is_set(): break
                    if raw == "":
                        if t=="user_message" and d:
                            try: asyncio.create_task(handle(c, json.loads(d), ch))
                            except Exception as e: log.warning("parse: %s", e)
                        t,d="",""; continue
                    if raw.startswith(":"): continue
                    if raw.startswith("event:"): t=raw[6:].strip()
                    elif raw.startswith("data:"): d=raw[5:].lstrip()
        except Exception as e: log.warning("sse: %s", e)
        if not stop.is_set(): await asyncio.sleep(2)
async def main():
    stop=asyncio.Event(); loop=asyncio.get_running_loop()
    for s in (signal.SIGTERM, signal.SIGINT): loop.add_signal_handler(s, stop.set)
    async with httpx.AsyncClient() as c:
        boot=await fetch_boot(c); log.info("bootstrap OK agent=%s", boot.get("agent_name"))
        await sse(c, boot["channel"], stop)
asyncio.run(main())
BRIDGE_EOF
chmod +x /opt/taos/taos-openai-agents-sdk-bridge.py
cat > /etc/systemd/system/taos-openai-agents-sdk-bridge.service <<UNIT
[Unit]
Description=taOS-openai-agents-sdk bridge
After=network.target
[Service]
Type=simple
Environment=TAOS_BRIDGE_URL=$BRIDGE_URL
Environment=TAOS_AGENT_NAME=$AGENT_NAME
Environment=TAOS_LOCAL_TOKEN=$LOCAL_TOKEN
Environment=LITELLM_API_KEY=$LLM_KEY
Environment=TAOS_MODEL=$MODEL
Environment=OPENAI_API_KEY=$LLM_KEY
Environment=OPENAI_BASE_URL=http://127.0.0.1:4000/v1
ExecStart=/usr/bin/python3 /opt/taos/taos-openai-agents-sdk-bridge.py
Restart=on-failure
RestartSec=5
StandardOutput=append:/var/log/taos-openai-agents-sdk-bridge.log
StandardError=append:/var/log/taos-openai-agents-sdk-bridge.log
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now taos-openai-agents-sdk-bridge.service
echo "openai-agents-sdk-1.x" > /opt/taos/framework.version
log "done"

