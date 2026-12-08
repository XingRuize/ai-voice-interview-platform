"""Fixed interviewer lines (script.ALL_LINES: check-ins during long silences, 嗯，你说 when a brief interruption stops again,
好，不着急，你慢慢想 when the participant asks for time) are played from clips. Each was spoken once by the engine itself, in the
session voice and through the same say path as in a session, and is kept under data/lines/<voice>/. Played by the app they
sound at once (a say takes 0.5-1.2 s to start, tmp/sim/say_latency_probe.py, after 0.6 s of silence when the participant has a
turn open) and they leave the turn state of the engine alone (a say answers the open turn: an answer the participant is
still giving would get no reply of its own). Missing clips are made at app start and after each session; until then the
engine says the line."""
import asyncio, hashlib, logging, sys, time
import numpy as np, soundfile as sf
from .asr import asr, resample
from .config import DATA, PROJ, SOPHON_BRIDGE, SOPHON_VOICE, SOPHON_WS, SR_IN, SR_OUT

log = logging.getLogger("lines")
DIR = DATA / "lines" / SOPHON_VOICE
TAKES = 4                       # takes per line at most; the first one the recognizer hears word for word is kept
FILLERS = set("嗯恩啊哦呃额唔噢哎诶欸呀哈")
_cache = {}
_busy = False


def path(text): return DIR / (hashlib.sha1(text.encode("utf-8")).hexdigest()[:16] + ".wav")


def get(text):
    """The clip of a line (float32, SR_OUT), or None if it has not been made yet."""
    if text not in _cache:
        p = path(text)
        if not p.exists(): return None
        _cache[text] = sf.read(str(p), dtype="float32")[0]
    return _cache[text]


def missing(texts): return [t for t in texts if not path(t).exists()]


def _core(t): return "".join(ch for ch in (t or "") if ch.isalnum() and ch not in FILLERS)


def heard_right(heard, text):
    """The recognizer heard the line word for word in a take (fillers such as 嗯 aside: it writes them in several ways). The
    voice sometimes drops a word (a take of the 30 s check-in said 我换个说法 without 可以)."""
    a, b = _core(heard), _core(text)
    return bool(a) and a == b


def trim(x):
    nz = np.flatnonzero(np.abs(x) > 0.01)
    return x[max(0, nz[0] - int(0.02 * SR_OUT)): nz[-1] + int(0.12 * SR_OUT)] if nz.size else x[:0]


async def ensure(texts):
    """Make the clips that are missing (one engine session). Runs once at a time; returns at once when nothing is missing."""
    global _busy
    todo = missing(texts)
    if not todo or _busy: return
    _busy = True
    try: await _generate(todo)
    except Exception: log.exception("line clips: generation failed (the engine says these lines until they exist)")
    finally: _busy = False


async def _generate(texts):
    sys.path.insert(0, str(PROJ / "third_party" / "sophon-realtime" / "live"))
    from sophon_live.adapters import VllmOmniAdapter
    ad = VllmOmniAdapter(SOPHON_WS, SOPHON_BRIDGE)
    await ad.start(instructions="你是一名研究访谈员。", voice=SOPHON_VOICE, lang="zh", tools=[], history=[])
    stop = False

    async def silence():
        z = np.zeros(1600, np.float32); nxt = time.monotonic()
        while not stop:
            await ad.send_audio(z); nxt += 0.1; await asyncio.sleep(max(0.0, nxt - time.monotonic()))
    st = asyncio.create_task(silence())
    try:
        await asyncio.sleep(1.0)
        for text in texts:
            kept = None
            for k in range(TAKES):
                x = trim(await _speak(ad, text))
                if not x.size: continue
                heard = await asr.transcribe(resample(x, SR_OUT, SR_IN))
                log.info("line clip take %d of %r: %.2f s, heard %r", k + 1, text, len(x) / SR_OUT, heard)
                if heard_right(heard, text): kept = x; break
            if kept is None: log.warning("line clip for %r not made: no take was heard right", text); continue
            DIR.mkdir(parents=True, exist_ok=True); sf.write(str(path(text)), kept, SR_OUT, subtype="PCM_16"); _cache.pop(text, None)
            log.info("line clip saved: %r (%.2f s)", text, len(kept) / SR_OUT)
    finally:
        stop = True; st.cancel()
        try: await ad.close()
        except Exception: pass


async def _speak(ad, text):
    while not ad.q.empty(): ad.q.get_nowait()
    await ad.say(text); t0 = time.monotonic(); rid = None; pcm = []
    while time.monotonic() - t0 < 30:
        try: e = await asyncio.wait_for(ad.q.get(), 15)
        except asyncio.TimeoutError: break
        if e["t"] == "audio":
            rid = rid or e["rid"]; pcm.append(e["pcm"] if e["sr"] == SR_OUT else resample(e["pcm"], e["sr"], SR_OUT))
        elif e["t"] == "done" and rid is not None and e["rid"] == rid: break
    await asyncio.sleep(1.0)
    return np.concatenate(pcm) if pcm else np.zeros(0, np.float32)


_tasks = set()


def ensure_soon(texts):
    """Start making missing clips in the background (at app start, and when a session has ended and the engine is free)."""
    if not missing(texts) or _busy: return
    t = asyncio.get_running_loop().create_task(ensure(texts)); _tasks.add(t); t.add_done_callback(_tasks.discard)
