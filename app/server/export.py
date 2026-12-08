"""Zip export: per interview folder with session recordings, transcript and JSON; metadata.csv and incidents.csv at the top."""
import csv, io, json, os, time, zipfile
from .config import EXPORT_DIR

BOM = chr(0xFEFF)   # so Excel opens the CSV files as UTF-8
STATUS_ZH = {"not_started": "未开始", "in_progress": "进行中", "completed": "已完成", "stopped_safety": "已因安全原因终止"}
END_ZH = {"completed": "访谈完成", "participant_exit": "参与者主动结束", "disconnected": "连接断开", "safety_stop": "因安全风险终止", "server_error": "服务器错误", "silence_pause": "长时间无回应，已暂停"}

README = ("metadata.csv：每次会话一行（参与者信息、时间、结束原因、录音文件夹）。\nincidents.csv：安全事件。\n"
          "每个会话文件夹：mix_stereo.wav（左声道为参与者，右声道为访谈员，24kHz）、participant.wav（16kHz）、interviewer.wav（24kHz）、events.jsonl（时间线事件）。\n"
          "transcript.txt 为自动转写，方括号内为相对会话开始的时间；所有日期时间均为北京时间，可能有识别误差，以录音为准。\n")


def fmt(t):
    from datetime import datetime
    from .config import DISPLAY_TZ
    return datetime.fromtimestamp(t, DISPLAY_TZ).strftime("%Y-%m-%d %H:%M:%S") if t else ""


def hms(s):
    s = int(s or 0); return "%02d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60)


def build(details, name):
    path = EXPORT_DIR / name
    meta, incs = io.StringIO(), io.StringIO()
    mw = csv.writer(meta)
    mw.writerow(["participant_code", "username", "age", "notes", "interview_id", "interview_status", "session_id", "session_start", "session_end",
                 "end_reason", "start_item", "end_item", "duration_s", "audio_folder"])
    iw = csv.writer(incs)
    iw.writerow(["incident_id", "participant_code", "interview_id", "session_id", "time", "level", "category", "reason", "trigger_text",
                 "offset_s", "action", "emailed", "reviewed_by", "reviewed_at", "review_notes"])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for d in details:
            ivid = d["id"]; who = d["code"] or d["username"]; folder = "interview_%04d_%s" % (ivid, who)
            lines = ["访谈记录  参与者 %s  状态 %s" % (who, STATUS_ZH.get(d["status"], d["status"])), ""]
            for k, s in enumerate(d["sessions"], 1):
                sf = "%s/session_%04d" % (folder, s["id"])
                mw.writerow([d["code"], d["username"], d["age"], d["notes"], ivid, d["status"], s["id"], fmt(s["started_at"]), fmt(s["ended_at"]),
                             s["end_reason"], s["start_item"], s["end_item"], round(s["duration_s"] or 0, 1), sf])
                lines.append("== 第 %d 次会话（session_%04d）  %s 至 %s  （%s）" % (k, s["id"], fmt(s["started_at"]), fmt(s["ended_at"]),
                             END_ZH.get(s["end_reason"], s["end_reason"] or "进行中")))
                for t in s["turns"]:
                    lines.append("[%s] %s：%s" % (hms(t["t_start"]), "访谈员" if t["speaker"] == "interviewer" else "参与者", t["text"]))
                lines.append("")
                if s["rec_dir"] and os.path.isdir(s["rec_dir"]):
                    for f in ("mix_stereo.wav", "participant.wav", "interviewer.wav", "events.jsonl"):
                        p = os.path.join(s["rec_dir"], f)
                        if os.path.exists(p):
                            z.write(p, sf + "/" + f, compress_type=zipfile.ZIP_STORED if f.endswith(".wav") else zipfile.ZIP_DEFLATED)
            for x in d["incidents"]:
                iw.writerow([x["id"], d["code"], ivid, x["session_id"], fmt(x["created_at"]), x["level"], x["category"], x["reason"], x["trigger_text"],
                             x["t_offset"], x["action"], x["emailed"], x["reviewed_by"], fmt(x["reviewed_at"]), x["review_notes"]])
            z.writestr(folder + "/transcript.txt", "\n".join(lines))
            z.writestr(folder + "/interview.json", json.dumps(d, ensure_ascii=False, indent=1, default=str))
        z.writestr("metadata.csv", BOM + meta.getvalue())
        z.writestr("incidents.csv", BOM + incs.getvalue())
        z.writestr("README.txt", README)
    return path
