"""Text-only calls to Sophon's thinker (/v1/chat/completions) for tracking, notes and safety. Returns parsed JSON or None."""
import asyncio, json, logging, re
import aiohttp
from .config import SOPHON_HTTP

log = logging.getLogger("llm")
_model = None
_session = None


async def _http():
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
    return _session


async def model_id():
    global _model
    if _model is None:
        s = await _http()
        async with s.get(SOPHON_HTTP + "/v1/models") as r:
            _model = (await r.json())["data"][0]["id"]
    return _model


async def chat_json(system: str, user: str, max_tokens=300, retries=1):
    body = {"model": None, "stream": False, "modalities": ["text"], "language": "zh", "max_tokens": max_tokens,
            "temperature": 0.0, "top_p": 1.0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    for attempt in range(retries + 1):
        try:
            body["model"] = await model_id()
            s = await _http()
            async with s.post(SOPHON_HTTP + "/v1/chat/completions", json=body) as r:
                txt = await r.text()
                if r.status != 200: raise RuntimeError(f"HTTP {r.status}: {txt[:200]}")
                d = json.loads(txt)
                content = d["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
                m = re.search(r"\{.*\}", content, re.S)
                if not m: raise ValueError(f"no JSON in reply: {content[:200]}")
                return json.loads(m.group(0))
        except Exception as e:
            log.warning("chat_json attempt %d failed: %r", attempt, e)
            await asyncio.sleep(0.5)
    return None
