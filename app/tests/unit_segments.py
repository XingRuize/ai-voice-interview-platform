"""Offline check of how the engine plugin speaks long replies in segments (segreg.find_cut, talker.make_omni_output).
Text arrives token by token and the talker reads right behind it, as in a live reply (thinker tokenizer, CPU):
- every cut is after a clause or sentence end: none inside a word (亲身 | 经历) and no segment that starts with the
  punctuation of the one before (说点什么 | ？对这次访谈: the fresh talker voiced it as a pause, with a breath = the sigh);
- a reply with no punctuation is still cut; a finished reply is not cut after its last sentence end (empty segment);
- where a later segment starts, at most LEAD_KEEP silent frames are voiced before its first sound, and only there.
usage: CUDA_VISIBLE_DEVICES= VLLM_TARGET_DEVICE=cpu third_party/sophon-realtime/flash/.venv/bin/python app/tests/unit_segments.py"""
import os, sys, types, importlib.util
os.environ["SOPHON_SEG_SEEK_S"] = "6"; os.environ["SOPHON_SEG_FORCE_S"] = "9"
PROJ = "/SMIIPdata3/lh449/full_duoplex"; PLUGIN = PROJ + "/third_party/sophon-realtime/flash/plugin"
spec = importlib.util.spec_from_file_location("segreg_t", PLUGIN + "/sophon_realtime/segreg.py")
seg = importlib.util.module_from_spec(spec); spec.loader.exec_module(seg)
from transformers import AutoTokenizer
tok = AutoTokenizer.from_pretrained(PROJ + "/models/Sophon-Realtime-32B-Flash-4bit/thinker")
FAILS = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))
    if not ok: FAILS.append(name)
P = {}
def piece(k):
    if k not in P: P[k] = tok.decode([k])
    return P[k]
STOPS = tuple(seg.SOFT + seg.END + ".")
def stream(text):
    ids = tok(text)["input_ids"]; cuts = []; start = fed = 0
    for n in range(1, len(ids) + 1):
        fin = n == len(ids)
        while True:
            c = seg.find_cut(ids[:n], start, fed, piece, fin)
            if c is None: fed = n; break
            cuts.append(c); start = fed = c
    parts = []; s = 0
    for c in cuts + [len(ids)]: parts.append(tok.decode(ids[s:c])); s = c
    return ids, cuts, parts

sys.path.insert(0, PROJ + "/app")
from server.script import INTRO
replies = {
    "welcome": INTRO,
    "closing (session 148)": "你选择如实解释，因为有些事也瞒不住。今天你谈到了性别认同、生活中的异样眼光、就医经历和激素治疗，还有对未来的简单规划。最后还有没有想补充的，或者想对其他有类似经历的小伙伴说点什么？对这次访谈有什么感受或反馈吗？",
    "item 12 (session 148)": "你已经在接受激素治疗，但还没做手术。那在求职或工作中，如果身份证上的性别、姓名和外表不一致，你是怎么向 HR 或同事解释的呢？",
    "item 5 (session 148)": "你提到外貌是特别在意的部分，那在生活里有没有遇到过让你印象深刻的事，比如被误解、尴尬或者被歧视的经历？",
    "item 9 (session 148)": "你希望学计算机，过普通但能自给自足的生活。那在表达自己时，你觉得自己什么时候比较顺畅，什么时候又就不太想说呢？",
}
for name, text in replies.items():
    ids, cuts, parts = stream(text)
    bad = [c for c in cuts if piece(ids[c - 1]).rstrip(" ")[-1:] not in STOPS]
    lead = [p for p in parts[1:] if p[:1] in STOPS]
    check("%s: %d cut(s), all after a clause or sentence end" % (name, len(cuts)), not bad, " | ".join(parts))
    check("%s: no segment starts with punctuation" % name, not lead, lead)
    check("%s: nothing lost or doubled" % name, "".join(parts) == tok.decode(ids))
ids, cuts, parts = stream(replies["closing (session 148)"])
check("the closing question is its own segment, after the question before it", parts[-1] == "对这次访谈有什么感受或反馈吗？" and parts[-2].endswith("？"), parts)

flat = "我们今天聊了很多关于你自己的事情包括你小时候的感受上学时候的经历和家里人的态度还有你现在的生活和工作以及将来打算怎么安排自己的日子和身边的人相处的方式"
ids, cuts, parts = stream(flat + "。")
check("a reply with no punctuation is still cut (the voice must not run on for 30 s)", len(cuts) >= 1, " | ".join(parts))
last = "我们今天聊了很多关于你自己的事情包括你小时候的感受上学时候的经历和家里人的态度还有你现在的生活吗？"
ids, cuts, parts = stream(last)
check("a finished reply is not cut after its last sentence end", all(p for p in parts), parts)

# ---------- talker: silent frames where a later segment starts ----------
import torch
os.environ.setdefault("VLLM_TARGET_DEVICE", "cpu")
sys.path.insert(0, PLUGIN)
from sophon_realtime import nvml_fallback
nvml_fallback.vllm_platform()   # as in the engine: NVML that cannot read a GPU of the machine must not stop the import
try:
    from sophon_realtime import talker as T
except Exception as e:  # noqa: BLE001
    check("talker plugin imports on CPU", False, repr(e)); T = None
if T is not None:
    SIL, SPEECH = 5, 700
    class Out:            # what the upstream make_omni_output returns, for one decode step of a batch
        def __init__(self, codes, valid): self.multimodal_outputs = {"codes": {"audio": codes}, "meta": {"codec_frame_valid": valid}}
    def step(t, frames):  # frames: [(rid, cb0)] in batch order -> voiced flags
        codes = torch.tensor([[cb] + [1] * 15 for _, cb in frames]); valid = torch.ones(len(frames), dtype=torch.int8)
        infos = [{"request_id": r, "codes": {"audio": codes[i:i + 1]}} for i, (r, _) in enumerate(frames)]
        parent = T.Qwen3TTSTalkerForConditionalGeneration.make_omni_output
        T.Qwen3TTSTalkerForConditionalGeneration.make_omni_output = lambda self, mo, **kw: Out(codes, valid)
        try: out = T.SophonTTSTalker.make_omni_output(t, None, model_intermediate_buffer=infos)
        finally: T.Qwen3TTSTalkerForConditionalGeneration.make_omni_output = parent
        return [int(v) for v in out.multimodal_outputs["meta"]["codec_frame_valid"]]
    t = object.__new__(T.SophonTTSTalker)
    mask = torch.zeros(1024, dtype=torch.bool); mask[SIL] = True
    t.__dict__.update(_lead={"seg2": 0}, _silence_ban_frames=6, _silence_mask=mask)
    voiced = [step(t, [("first", SIL), ("seg2", SIL)]) for _ in range(5)]
    check("a later segment: %d silent frames voiced before its first sound, the rest not" % T.LEAD_KEEP,
          [v[1] for v in voiced] == [1] * T.LEAD_KEEP + [0] * (5 - T.LEAD_KEEP), [v[1] for v in voiced])
    check("  ... other requests in the batch are not touched", all(v[0] == 1 for v in voiced))
    v = step(t, [("seg2", SPEECH)]); v2 = step(t, [("seg2", SIL)])
    check("its first sound is voiced, and pauses after it are kept", v == [1] and v2 == [1] and "seg2" not in t._lead, (v, v2))

print("\nall passed" if not FAILS else "\n%d failed: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
