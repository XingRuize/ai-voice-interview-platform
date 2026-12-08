"""Offline check of the engine plugin: a session.update changes the turn-taking of the live session at once (before, it
waited for the next reply append, so every change came one turn late: the question / statement fallback and the
short-answer nudge). Also: the ban list is capped. No GPU, no running engine.
usage: CUDA_VISIBLE_DEVICES= VLLM_TARGET_DEVICE=cpu third_party/sophon-realtime/flash/.venv/bin/python app/tests/unit_engine_update.py"""
import sys, threading, types
from sophon_realtime import duplex as D

FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)

def cfg(**eb):
    return types.SimpleNamespace(instructions="x", temperature=0.7, max_tokens=320, voice="brand", tools=None, extra_body=eb)

buf = types.SimpleNamespace(lock=threading.Lock(), fb_s=5.0, minrel_s=1.0, minrel_after_s=1.5)
plugin = types.SimpleNamespace(_keys={"k1": buf})
up = D.SophonRealtimeDuplexPlugin.runtime_config_for_update

rc = up(plugin, cfg(bridge_key="k1", turn_fallback_s=0.2), {})
check("session.update sets the fallback of the live session at once", buf.fb_s == 0.2, buf.fb_s)
check("  ... and still returns it for the next reply", rc["turn_fallback_s"] == 0.2)
up(plugin, cfg(bridge_key="k1", turn_fallback_s=2.0, min_release_s=0.8), {})
check("back to the statement wait, and the minimum pause", buf.fb_s == 2.0 and buf.minrel_s == 0.8 and buf.minrel_after_s == 1.5)
up(plugin, cfg(bridge_key="other", turn_fallback_s=0.2), {})
check("another session key: this session unchanged", buf.fb_s == 2.0)
up(plugin, cfg(turn_fallback_s=0.2), {})
check("no key (before the session is bound): nothing changed", buf.fb_s == 2.0)
up(plugin, cfg(bridge_key="k1"), {})
check("update without turn-taking values: unchanged", buf.fb_s == 2.0)
up(plugin, cfg(bridge_key="k1", turn_fallback_s="abc"), {})
check("bad value: ignored, no crash", buf.fb_s == 2.0)
rc = up(types.SimpleNamespace(), cfg(bridge_key="k1", turn_fallback_s=0.2), {})
check("plugin without sessions yet: no crash", rc["turn_fallback_s"] == 0.2)
check("by default the model is shown the session record of past turns", rc["client_history"] is False)
rc = up(plugin, cfg(bridge_key="k1", client_history=True, history=[{"role": "user", "text": "G"}]), {})
check("client_history: the client sends the conversation itself", rc["client_history"] is True and rc["history"][-1]["text"] == "G")
rc = up(plugin, cfg(bridge_key="k1", avoid=["%08d" % i for i in range(150)] + ["x", 5]), {})
check("ban list: only strings of 2-40 characters, at most 100", len(rc["avoid"]) == 100 and all(isinstance(w, str) for w in rc["avoid"]))
# bridge /said: a line the client played itself answers the user turn before it, like a say
said = D.SophonRealtimeDuplexPlugin._bridge_said
def sbuf(speech_ms, silence_ms, spec=None):
    b = D.SophonBuffer(); b.utt.extend(b"\0" * 6400); b.speech_ms, b.silence_ms, b.spec_id = speech_ms, silence_ms, spec
    b.dropped = []; b.owner_drop = b.dropped.append; b.prev_user = object(); b.retry = {"x": 1}; return b
b = sbuf(1600.0, 1200.0, spec="spec1"); pl = types.SimpleNamespace(_keys={"k1": b})
ok = said(pl, "k1", "好，不着急，你慢慢想。")
check("said after the user stopped: their turn is answered (no reply, draft or resend of its own)", ok and b.speech_ms == 0 and not b.utt
      and b.dropped == ["spec1"] and b.spec_id is None and b.retry is None and b.prev_user is None)
check("  ... and the line is kept in history as a turn of the interviewer", b.history[-1] == {"user": None, "a_audio": None, "a_text": "好，不着急，你慢慢想。"})
b = sbuf(1600.0, 100.0); pl = types.SimpleNamespace(_keys={"k1": b}); g = b.gen
check("said while the user is talking again: their speech is left alone", said(pl, "k1", "x") and b.speech_ms == 1600.0 and len(b.utt) == 6400 and b.gen == g)
b = sbuf(0.0, 0.0); pl = types.SimpleNamespace(_keys={"k1": b})
check("said with no speech in the turn: kept in history only", said(pl, "k1", "不着急，可以慢慢想。") and b.history[-1]["a_text"] == "不着急，可以慢慢想。")
check("said for an unknown session or with no text: refused", not said(pl, "k2", "x") and not said(pl, "k1", "  "))
# banned phrases become token ids in the plugin (duplex requests skip vLLM conversion of bad_words)
import pickle, msgspec
from transformers import AutoTokenizer
from vllm import SamplingParams
tok = AutoTokenizer.from_pretrained("/SMIIPdata3/lh449/full_duoplex/models/Sophon-Realtime-32B-Flash-4bit/thinker")
replies = ["你提到声音和喉结是让你最在意的地方，特别是开口说话时，别人能立刻察觉。这确实会带来不少压力。",
           "你提到初中时就开始感觉和男生不一样，后来通过查资料了解到跨性别这个概念。能具体说说是什么样的感受吗？",
           "你提到小时候就发现自己和男生朋友的兴趣不同，比如他们喜欢变形金刚、开车，而你更喜欢过家家。"]
for a in replies:
    t = "".join(a.split()); wins = [t[i:i + 8] for i in range(len(t) - 7)]
    ids = D._bad_word_ids(tok, wins); full = tok.encode(a, add_special_tokens=False)
    hits = [w for w in ids if any(full[j:j + len(w)] == w for j in range(len(full) - len(w) + 1))]
    first = min((j + len(w) for w in hits for j in range(len(full) - len(w) + 1) if full[j:j + len(w)] == w), default=None)
    check("saying %s... again is blocked within its first tokens" % a[:8], ids and all(isinstance(x, int) for w in ids for x in w)
          and first is not None and first <= 8, "%d of %d phrases match, first block at token %s of %d" % (len(hits), len(ids), first, len(full)))
p = SamplingParams(temperature=0.7); p.bad_words = None; p._bad_words_token_ids = D._bad_word_ids(tok, ["你提到声音和喉结"])
check("SamplingParams carries the token ids", p.bad_words_token_ids == [tok.encode("你提到声音和喉结", add_special_tokens=False)])
check("  ... through pickle (to the stage process)", pickle.loads(pickle.dumps(p)).bad_words_token_ids == p.bad_words_token_ids)
check("  ... and through msgpack", msgspec.msgpack.decode(msgspec.msgpack.encode(p), type=SamplingParams).bad_words_token_ids == p.bad_words_token_ids)
p.update_from_tokenizer(tok)
check("  ... and vLLM leaves them alone when it does run its own conversion", p.bad_words_token_ids is not None and len(p.bad_words_token_ids) == 1)
print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
