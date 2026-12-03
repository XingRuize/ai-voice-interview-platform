"""Risk alert e-mails via SMTP. Settings (entered by an administrator on the settings page):
smtp = {host, port, security: starttls|ssl|none, username, password, sender}; alert_recipients = [addresses].
The alert contains no interview content: participant code, time, risk category and where to review."""
import asyncio, smtplib, ssl, time
from email.message import EmailMessage
from email.utils import formataddr
from . import db

CATEGORY_ZH = {"suicide": "自杀风险", "self_harm": "自伤风险", "harm_others": "伤害他人风险", "abuse": "正在遭受伤害",
               "acute_crisis": "急性心理危机", "distress": "强烈痛苦情绪", "none": "其他"}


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
        s.quit()


async def send_alert(incident_id: int):
    inc = db.q1("SELECT * FROM incidents WHERE id=?", (incident_id,))
    who = db.q1("SELECT u.code, u.username FROM interviews i JOIN users u ON u.id=i.user_id WHERE i.id=?", (inc["interview_id"],))
    from datetime import datetime
    from .config import DISPLAY_TZ
    when = datetime.fromtimestamp(inc["created_at"], DISPLAY_TZ).strftime("%Y-%m-%d %H:%M:%S") + "（北京时间）"
    level = "访谈已自动终止" if inc["level"] == "high" else "已标记，访谈继续"
    subject = f"【访谈安全提醒】{CATEGORY_ZH.get(inc['category'], '风险')} · 参与者 {who['code'] or who['username']}"
    body = (f"访谈平台检测到一次风险事件。\n\n参与者编号：{who['code'] or who['username']}\n时间：{when}\n类型：{CATEGORY_ZH.get(inc['category'], inc['category'])}\n"
            f"处理：{level}\n事件编号：{incident_id}\n\n为保护参与者隐私，本邮件不包含访谈内容。请登录管理后台的“安全事件”页面查看详情并完成复核。\n")
    try:
        await asyncio.to_thread(_send, subject, body, db.get_setting("alert_recipients") or [])
        db.run("UPDATE incidents SET emailed=1, email_error=NULL WHERE id=?", (incident_id,))
    except Exception as e:
        db.run("UPDATE incidents SET email_error=? WHERE id=?", (repr(e)[:300], incident_id))


async def send_test(to):
    await asyncio.to_thread(_send, "【访谈平台】测试邮件", "这是一封测试邮件：安全提醒邮件配置正常。", [to])
