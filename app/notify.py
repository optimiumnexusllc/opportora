"""Envoi quotidien des alertes : e-mail (SMTP), WhatsApp Cloud API, Telegram."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import BASE_DIR, get_settings
from .i18n import translator
from .models import Company, Match

log = logging.getLogger("sikatenders.notify")
_env = Environment(loader=FileSystemLoader(BASE_DIR / "templates"), autoescape=select_autoescape())


def render_email(company: Company, matches: list[Match]) -> str:
    lang = company.language or "fr"
    return _env.get_template("email_digest.html").render(company=company, matches=matches, settings=get_settings(),
                                                         lang=lang, t=translator(lang))


def render_text(company: Company, matches: list[Match]) -> str:
    s = get_settings()
    en = company.language == "en"
    head = f"{len(matches)} tender(s) for" if en else f"{len(matches)} appel(s) d'offres pour"
    lines = [f"*{s.app_name}* — {head} {company.name}", ""]
    for i, m in enumerate(matches, 1):
        t = m.tender
        dl = f" | {'deadline' if en else 'limite'} {t.deadline:%d/%m/%Y}" if t.deadline else ""
        lines += [f"{i}. {t.title[:140]} ({t.country}{dl})", f"   {s.base_url}/app/ao/{t.id}"]
    lines += ["", "Summary and full checklist in your account." if en else "Résumé et check-list complète dans votre espace."]
    return "\n".join(lines)


def send_email(to: str, subject: str, html: str) -> bool:
    s = get_settings()
    if not (s.smtp_host and to):
        log.info("SMTP non configuré — e-mail pour %s non envoyé", to)
        return False
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, s.smtp_from, to
    msg.set_content("Ouvrez ce message dans un client compatible HTML.")
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)
    return True


def send_whatsapp(phone: str, text: str) -> bool:
    s = get_settings()
    if not (s.whatsapp_token and s.whatsapp_phone_id and phone):
        return False
    r = httpx.post(
        f"https://graph.facebook.com/v21.0/{s.whatsapp_phone_id}/messages",
        headers={"Authorization": f"Bearer {s.whatsapp_token}"},
        json={"messaging_product": "whatsapp", "to": phone.lstrip("+"), "type": "text", "text": {"body": text[:4000]}},
        timeout=30,
    )
    r.raise_for_status()
    return True


def send_telegram(chat_id: str, text: str) -> bool:
    s = get_settings()
    if not (s.telegram_bot_token and chat_id):
        return False
    r = httpx.post(
        f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage",
        json={"chat_id": chat_id, "text": text[:4000], "parse_mode": "Markdown"},
        timeout=30,
    )
    r.raise_for_status()
    return True


def deliver(company: Company, matches: list[Match]) -> dict:
    if not matches:
        return {}
    s = get_settings()
    out = {}
    subject = translator(company.language or "fr")("email_subject", app=s.app_name, n=len(matches))
    for channel, fn in (
        ("email", lambda: send_email(company.notify_email, subject, render_email(company, matches))),
        ("whatsapp", lambda: send_whatsapp(company.notify_whatsapp, render_text(company, matches))),
        ("telegram", lambda: send_telegram(company.notify_telegram_chat, render_text(company, matches))),
    ):
        try:
            out[channel] = fn()
        except Exception as exc:  # noqa: BLE001
            log.exception("échec %s pour %s", channel, company.name)
            out[channel] = f"erreur: {exc}"
    return out
