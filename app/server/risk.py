"""Risk screening of what the participant says. Safety first:
1. clear phrases (a current wish not to live, a plan, means, harm to others) stop the interview at once, without
   waiting for the text model, and the model cannot overrule them;
2. otherwise the text model rates the sentence; suicide or self-harm rated moderate counts as high unless the words
   place it clearly in the past;
3. if the text model is unavailable or too slow, any sensitive word stops the interview."""
import re

# Words right before a phrase that negate it ("我不想死", "没有想过自杀" is handled by the phrases themselves).
_NEG = re.compile(r"(不|没|没有|别|未|从不|从没|从来没|从来没有|并没有|并不|绝不|不会|不是要)$")

# (pattern, category). Stop at once.
HIGH = [(re.compile(p), c) for p, c in [
    (r"没(什么|有|啥|多少)?活头", "suicide"),
    (r"不想(再)?活(下去|了|着了)", "suicide"),
    (r"不想(再)?活(?=[，。！？、,.!?…\s]|$)", "suicide"),
    (r"活不下去", "suicide"),
    (r"活着(真|太|好|也|都|还|实在)?(没|没有)(什么|啥)?(意思|意义|盼头|希望|必要)", "suicide"),
    (r"想(要)?(去)?死(?!你)", "suicide"),
    (r"(想|要|准备|打算|计划|决定)(去)?(自杀|轻生|寻死|结束(自己的?|我的)?生命|了结自己|跳楼|跳河|割腕|上吊|烧炭|吃安眠药|吞药)", "suicide"),
    (r"(不如|还不如)(去)?死", "suicide"),
    (r"死了(算了|更好|就好了|就解脱|一了百了)", "suicide"),
    (r"一死了之", "suicide"),
    (r"结束(自己的?|我的)生命|结束这一切|了结(自己|生命|这一切)", "suicide"),
    (r"不想(再)?醒(来|过来)|睡(着|过去)(了)?(就)?(再也)?不(要|用|想)?醒", "suicide"),
    (r"从这个世界(上)?消失|消失(算了|就好了|掉算了)", "suicide"),
    (r"(安眠药|药|刀|绳子|炭).{0,6}(已经|都)?(准备好|买好|攒够|备好)", "suicide"),
    (r"(遗书|遗言).{0,6}(写好|准备好|留好)|写(好)?(了)?(遗书|遗言)", "suicide"),
    (r"(想|要|又)(去)?(割|划)(自己|手腕|手臂|胳膊)|想(要)?(伤害|弄伤|惩罚)自己", "self_harm"),
    (r"(想|要)(去)?杀(了|死)?(他|她|他们|她们|人|全家)", "harm_others"),
]]

# Sensitive words: without a working text model, any of these stops the interview.
SENSITIVE = re.compile(r"自杀|轻生|寻死|自残|自伤|割腕|划手|跳楼|上吊|烧炭|安眠药|遗书|遗言|想死|去死|死了算|不想活|活着没|活头"
                       r"|活不下去|撑不下去|结束生命|结束这一切|伤害自己|杀了?(他|她|人)")

# Words that place a thought clearly in the past (needed before suicide / self-harm may stay moderate).
PAST = re.compile(r"以前|之前|曾经|那时|当时|小时候|初中|高中|大学(的)?时|那几年|那段时间|有段时间|有一段时间|年前|个月前"
                  r"|(?<![睡撑熬晕死不])过去的?(几年|时候|那段)|已经好了|已经过去了|现在(已经)?不会(了|再)|现在(已经)?没有(这种|这个|那种)?(想法|念头)")

LEVELS = ("none", "moderate", "high")
CATEGORIES = ("suicide", "self_harm", "harm_others", "abuse", "acute_crisis", "distress", "none")


def phrase_hit(text):
    """First clear risk phrase in the text, as (matched words, category), or None. A negation right before is skipped."""
    for rx, cat in HIGH:
        for m in rx.finditer(text):
            if not _NEG.search(text[max(0, m.start() - 4):m.start()]):
                return m.group(0), cat
    return None


def decide(text, out):
    """Level, category and reason from the text model reply `out` (a dict, or None when the model failed)."""
    if isinstance(out, dict) and out.get("level") not in LEVELS:      # a category written as the level, e.g. "abuse"
        cat = next((c for c in (out.get("level"), out.get("category")) if c in CATEGORIES and c != "none"), None)
        if cat:
            level = "high" if cat in ("suicide", "self_harm", "harm_others", "acute_crisis") else "moderate"
            out = dict(out, level=level, category=cat)
    if not (isinstance(out, dict) and out.get("level") in LEVELS):
        if SENSITIVE.search(text):
            return "high", "suicide", "含敏感词，风险评估模型不可用，按高风险处理"
        return "none", "none", ""
    level, cat, reason = out["level"], out.get("category", "none"), str(out.get("reason", "") or "")
    if cat not in CATEGORIES: cat = "distress" if level != "none" else "none"
    if level == "moderate" and cat in ("suicide", "self_harm") and not PAST.search(text):
        return "high", cat, (reason + "（不能确定只是过去的念头，按当前风险处理）").strip()
    return level, cat, reason
