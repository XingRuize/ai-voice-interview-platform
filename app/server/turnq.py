"""The turn question of the voice engine, asked by the app: has the participant finished, not finished, only back-channelled,
or are they still searching for words / asking to wait? Same question, wording and option order as the engine plugin asks at
each pause (third_party/sophon-realtime/flash/plugin/sophon_realtime/duplex.py: TURN_Q, TPL, perm_of, turn_prob_http; checked
by unit_floor.py), sent to the same model (stage 0 of the engine: one token with logprobs, about 0.1-0.2 s).
Used when a brief interruption has stopped again: only a participant who had not finished is told 嗯，你说 (a complete short
question such as 什么？ is answered by the engine, a back-channel lets it resume)."""
import asyncio, base64, hashlib, io, json, logging, random, urllib.request, wave
import numpy as np
from .config import SOPHON_HTTP

log = logging.getLogger("turnq")
Q = "用户现在处于什么话轮状态？"
OPTS = ["话说完了，可以接话", "句子没说完，还在继续", "简短附和，不是要接话", "还在组织语言，或要求先等一下"]
KEYS = ("finished", "unfinished", "backchannel", "wait")
TPL = ("问题：{q}", "选项：", "请只回答正确选项的字母。", "用户说：<|audio|>", "助手刚才说的是：“{c}”")
LET = "ABCDEFGHIJ"
TIMEOUT_S = 3.0
_model = None


def perm_of(qid, opts, seed=0):
    key = "\x1f".join([qid, "\x1e".join(opts), str(seed)]).encode()
    rng = random.Random(int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big"))
    p = list(range(len(opts))); rng.shuffle(p); return p


def question(said):
    tq, to, ti, head, sd = TPL; p = perm_of("turn", OPTS)
    s = " ".join((said or "").split())[-300:]
    text = (sd.format(c=s) + "\n\n" if s else "") + head + "\n\n" + "\n".join(
        [tq.format(q=Q), "", to] + ["%s. %s" % (LET[i], OPTS[j]) for i, j in enumerate(p)] + ["", ti])
    return text, p


def _ask(audio16k, said):
    global _model
    if _model is None:
        with urllib.request.urlopen(SOPHON_HTTP + "/v1/models", timeout=TIMEOUT_S) as r: _model = json.load(r)["data"][0]["id"]
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes((np.clip(audio16k, -1, 1) * 32767).astype(np.int16).tobytes())
    text, perm = question(said)
    body = {"model": _model, "modalities": ["text"], "max_tokens": 1, "temperature": 0, "logprobs": True, "top_logprobs": 20,
            "sampling_params_list": [{"temperature": 0.0, "max_tokens": 1, "logprobs": 20}],
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [{"type": "text", "text": text},
                                                      {"type": "input_audio", "input_audio": {"data": base64.b64encode(bio.getvalue()).decode(), "format": "wav"}}]}]}
    req = urllib.request.Request(SOPHON_HTTP + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r: j = json.load(r)
    top = {}
    for tk in j["choices"][0]["logprobs"]["content"][0]["top_logprobs"]:
        k = tk["token"].strip()
        if k not in top or tk["logprob"] > top[k]: top[k] = tk["logprob"]
    z = np.array([top.get(LET[i], -1e9) for i in range(len(perm))]); z = np.exp(z - z.max()); z /= z.sum()
    return {k: float(z[perm.index(j)]) for j, k in enumerate(KEYS)}


async def state(audio16k, said=""):
    """Probabilities of the four turn states for this utterance (dict over KEYS), or None if the engine did not answer in time."""
    try: return await asyncio.wait_for(asyncio.to_thread(_ask, audio16k, said), TIMEOUT_S + 0.5)
    except Exception as e:
        log.warning("turn question failed: %r", e); return None
