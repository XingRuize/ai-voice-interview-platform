"""Risk alert e-mails via SMTP. Settings (entered by an administrator on the settings page):
smtp = {host, port, security: starttls|ssl|none, username, password, sender}; alert_recipients = [addresses].
Two kinds of recipients (2026-12-08):
- the research team (alert_recipients: researchers, a hospital, counsellors): every alerted incident of every participant
  (high risk; moderate too if alert_on_moderate) with participant code, time, risk category and what was done; never
  interview content.
- the emergency contact of the participant (users.ec_email, entered by the participant on the start page together with the
  name this contact knows them by, ec_name, and their consent): high-risk incidents of that participant only. A short mail
  that asks them to get in touch soon, with the support hotlines; no study topic, no risk category, no interview content
  (the contact may not know what the study is about).
Test accounts (users.test_kind): "manual" (a person trying the platform, e.g. tester01) is alerted like anyone else with
【测试】 at the front of the subject, and the mail to the contact says plainly that nothing has happened; "auto" (the
automated tests, test_p*) is never e-mailed.
Each mail that cannot be sent is tried again after 1, 5, 15 and 60 minutes; one not sent when the app stops is sent at the
next start if it is less than a day old (resend_pending). The incident row says how each went: emailed, email_error (team);
contact_to, contact_name (where the contact mail went, fixed at its first try), contact_emailed, contact_email_error.
Sender since 2026-12-08: a QQ mailbox (smtp.qq.com, 465, SSL/TLS, the full address as user and sender, its 授权码)."""
import asyncio, logging, smtplib, ssl, time
from email.message import EmailMessage
from email.utils import formataddr
from . import db, script

log = logging.getLogger("mailer")
CATEGORY_ZH = {"suicide": "自杀风险", "self_harm": "自伤风险", "harm_others": "伤害他人风险", "abuse": "正在遭受伤害",
               "acute_crisis": "急性心理危机", "distress": "强烈痛苦情绪", "none": "其他"}
RETRY_S = (60, 240, 600, 2700)           # waits between tries: sent at 0, 1, 5, 15 and 60 minutes
RESEND_MAX_AGE_S = 24 * 3600
COLS = {"team": ("emailed", "email_error"), "contact": ("contact_emailed", "contact_email_error")}
_tasks = set()                           # running alerts (a task nobody holds can be collected before it is done)


def _send(subject, body, recipients):
    cfg = db.get_setting("smtp") or {}
    if not cfg.get("host") or not recipients: raise RuntimeError("未配置邮件服务器或收件人")
    msg = EmailMessage(); msg["Subject"] = subject
    msg["From"] = formataddr(("访谈平台安全提醒", cfg.get("sender") or cfg.get("username")))
    msg["To"] = ", ".join(recipients); msg.set_content(body)
    port, sec = int(cfg.get("port") or 587), cfg.get("security", "starttls")
    ctx = ssl.create_default_context()
    if sec == "ssl":
        s = smtplib.SMTP_SSL(cfg["host"], port, context=ctx, timeout=20)
    else:
        s = smtplib.SMTP(cfg["host"], port, timeout=20)
        if sec == "starttls": s.starttls(context=ctx)
    try:
        if cfg.get("username"): s.login(cfg["username"], cfg.get("password", ""))
        s.send_message(msg)
    finally:
        try: s.quit()
        except Exception: s.close()   # only the goodbye failed (smtp.qq.com often answers QUIT after a send with garbage):
                                      # the message was accepted, or the error above stands; never a reason to send again


def alert(incident_id: int):
    """Send the alerts for this incident in the background (with their retries)."""
    t = asyncio.create_task(send_alert(incident_id)); _tasks.add(t); t.add_done_callback(_tasks.discard)
    return t


def _team_mail(inc, who, test):
    from datetime import datetime
    from .config import DISPLAY_TZ
    pid = who["code"] or who["username"]
    when = datetime.fromtimestamp(inc["created_at"], DISPLAY_TZ).strftime("%Y-%m-%d %H:%M:%S") + "（北京时间）"
    level = "访谈已自动终止" if inc["level"] == "high" else "已标记，访谈继续"
    contact = ""
    if inc["level"] == "high":
        contact = ("紧急联系人：参与者填写的紧急联系人也会收到一封简短的提醒（不含研究主题、风险类别和访谈内容）。\n" if inc["contact_to"]
                   else "紧急联系人：参与者没有填写。\n")
    subject = ("【测试】" if test else "") + f"【访谈安全提醒】{CATEGORY_ZH.get(inc['category'], '风险')} · 参与者 {pid}"
    body = (("这是测试账号的事件（平台测试，不是正式参与者）。\n\n" if test else "") +
            f"访谈平台检测到一次风险事件。\n\n参与者编号：{pid}\n时间：{when}\n类型：{CATEGORY_ZH.get(inc['category'], inc['category'])}\n"
            f"处理：{level}\n事件编号：{inc['id']}\n{contact}\n为保护参与者隐私，本邮件不包含访谈内容。请登录管理后台的“安全事件”页面查看详情并完成复核。\n")
    return subject, body


def _contact_mail(name, test):
    """To the emergency contact: who, that they should get in touch, where to get help. Nothing about the study or the risk."""
    hl = db.get_setting("hotlines", script.DEFAULT_HOTLINES) or []
    lines = "\n".join("· %s：%s%s" % (h["name"], h["number"], "（%s）" % h["note"] if h.get("note") else "") for h in hl)
    subject = ("【测试】" if test else "") + f"【紧急联系人提醒】请尽快联系{name}"
    body = (("【测试】这是一封测试邮件：有人在测试访谈平台，并没有发生真实的紧急情况，您不需要做任何事。\n\n" if test else "") +
            f"您好：\n\n{name}在参加一项线上访谈时，谈到了一些让我们担心 TA 安全的情况，访谈已经暂停。"
            f"{name}之前把您填写为紧急联系人，并同意在这种情况下由我们通知您。\n\n"
            f"请您尽快联系{name}，问问 TA 现在怎么样，陪伴 TA。如果 TA 有立即的危险，请马上拨打 110 或 120。\n\n"
            f"可以求助的心理援助热线：\n{lines}\n\n为保护 TA 的隐私，这封邮件不包含访谈的内容。\n")
    return subject, body


async def _deliver(incident_id, kind, subject, body, recipients):
    """One mail of an incident (kind: team | contact), with the retries; recipients() is read again at each try."""
    done, err = COLS[kind]
    for k, wait in enumerate((0,) + RETRY_S):
        if wait: await asyncio.sleep(wait)
        if (db.q1(f"SELECT {done} AS d FROM incidents WHERE id=?", (incident_id,)) or {}).get("d"): return
        try:
            await asyncio.to_thread(_send, subject, body, recipients())
            db.run(f"UPDATE incidents SET {done}=1, {err}=NULL WHERE id=?", (incident_id,))
            log.info("incident %s: %s alert e-mail sent (try %d)", incident_id, kind, k + 1); return
        except Exception as e:
            db.run(f"UPDATE incidents SET {err}=? WHERE id=?", ("第 %d 次：%s" % (k + 1, repr(e)[:280]), incident_id))
            log.warning("incident %s: %s alert e-mail try %d failed: %r", incident_id, kind, k + 1, e)
    log.error("incident %s: %s alert e-mail not sent after %d tries", incident_id, kind, len(RETRY_S) + 1)


async def send_alert(incident_id: int):
    """The mails of this incident: the research team always (the caller decides: high risk, or moderate when switched on);
    the emergency contact of the participant for high risk."""
    inc = db.q1("SELECT * FROM incidents WHERE id=?", (incident_id,))
    who = db.q1("SELECT u.code, u.username, u.test_kind, u.ec_email, u.ec_name FROM interviews i JOIN users u ON u.id=i.user_id WHERE i.id=?",
                (inc["interview_id"],))
    if who["test_kind"] == "auto":
        log.info("incident %s: automated test account, no alert e-mail", incident_id); return
    test = who["test_kind"] == "manual"
    if inc["level"] == "high" and inc["contact_to"] is None and who["ec_email"]:
        db.run("UPDATE incidents SET contact_to=?, contact_name=? WHERE id=? AND contact_to IS NULL", (who["ec_email"], who["ec_name"], incident_id))
        inc = db.q1("SELECT * FROM incidents WHERE id=?", (incident_id,))
    jobs = [_deliver(incident_id, "team", *_team_mail(inc, who, test), lambda: db.get_setting("alert_recipients") or [])]
    if inc["level"] == "high" and inc["contact_to"]:
        to = inc["contact_to"]
        jobs.append(_deliver(incident_id, "contact", *_contact_mail(inc["contact_name"] or "你的朋友", test), lambda: [to]))
    await asyncio.gather(*jobs)


def resend_pending():
    """At start-up: mails that had not gone out when the app stopped, if less than a day old."""
    mod = db.get_setting("alert_on_moderate", False)
    rows = db.q("SELECT x.id, x.level, x.emailed, x.contact_emailed, x.contact_to, u.ec_email FROM incidents x JOIN interviews i ON i.id=x.interview_id "
                "JOIN users u ON u.id=i.user_id WHERE x.created_at>? AND (u.test_kind IS NULL OR u.test_kind<>?)", (time.time() - RESEND_MAX_AGE_S, "auto"))
    ids = [r["id"] for r in rows if (not r["emailed"] and (r["level"] == "high" or mod))
           or (r["level"] == "high" and not r["contact_emailed"] and (r["contact_to"] or r["ec_email"]))]
    for i in ids: alert(i)
    if ids: log.info("alert e-mails not sent before the restart: %s", ids)
    return ids


async def send_test(to):
    await asyncio.to_thread(_send, "【访谈平台】测试邮件", "这是一封测试邮件：安全提醒邮件配置正常。", [to])
