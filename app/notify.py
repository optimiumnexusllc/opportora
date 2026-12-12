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
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import DeviceToken, User

    with SessionLocal() as db:
        push_tokens = list(db.scalars(select(DeviceToken.token).join(User, User.id == DeviceToken.user_id)
                                      .where(User.company_id == company.id)))
    first = matches[0].tender
    push_title = subject
    push_body = first.title if len(matches) == 1 else f"{first.title} (+{len(matches) - 1})"
    for channel, fn in (
        ("email", lambda: send_email(company.notify_email, subject, render_email(company, matches))),
        ("whatsapp", lambda: send_whatsapp(company.notify_whatsapp, render_text(company, matches))),
        ("telegram", lambda: send_telegram(company.notify_telegram_chat, render_text(company, matches))),
        ("push", lambda: send_push(push_tokens, push_title, push_body, {"tender_id": first.id})),
    ):
        try:
            out[channel] = fn()
        except Exception as exc:  # noqa: BLE001
            log.exception("échec %s pour %s", channel, company.name)
            out[channel] = f"erreur: {exc}"
    return out


def send_partner_request(sender, user, target, tender, message: str) -> bool:
    """Prévient l'entreprise contactée. Ses coordonnées ne sont jamais montrées : c'est elle qui répond."""
    from html import escape as e

    s = get_settings()
    en = target.language == "en"
    t = translator("en" if en else "fr")
    subject = (f"{s.app_name}: {sender.name} would like to partner with you" if en
               else f"{s.app_name} : {sender.name} souhaite s'associer avec vous")
    contact = f"{e(user.full_name or '')} &lt;{e(user.email)}&gt;"
    if sender.website.startswith(("http://", "https://")):
        contact += f" · <a href='{e(sender.website)}'>{e(sender.website)}</a>"
    parts = [
        f"<p>{t('partner_mail_intro', company=e(sender.name), country=e(sender.country))}</p>",
        f"<p><strong>{t('partner_offer')}</strong> {e(sender.partnership_offer or '—')}</p>",
        f"<p><strong>Message :</strong> {e(message)}</p>" if message else "",
        (f"<p><strong>{t('tender')} :</strong> <a href='{s.base_url}/app/ao/{tender.id}'>{e(tender.title)}</a></p>"
         if tender else ""),
        f"<p><strong>Contact :</strong> {contact}</p>",
        f"<p style='color:#5d6b63;font-size:13px'>{t('partner_mail_footer')} {s.base_url}/app/partenaires</p>",
    ]
    return send_email(target.notify_email, subject, "".join(parts))


def send_password_reset(user, token: str) -> bool:
    s = get_settings()
    lang = user.company.language if user.company else "fr"
    t = translator(lang)
    link = f"{s.base_url}/reinitialiser?token={token}"
    html = (f"<p>{t('reset_mail_body')}</p><p><a href='{link}'>{link}</a></p>"
            f"<p style='color:#5d6b63;font-size:13px'>{t('reset_mail_ignore')}</p>")
    return send_email(user.email, t("reset_mail_subject", app=s.app_name), html)


def send_push(tokens: list[str], title: str, body: str, data: dict | None = None) -> int:
    """Notifications push via le service Expo (Android et iOS). Renvoie le nombre de messages acceptés."""
    if not tokens:
        return 0
    messages = [{"to": tk, "title": title[:120], "body": body[:180], "data": data or {}, "sound": "default"}
                for tk in tokens]
    sent = 0
    for i in range(0, len(messages), 100):  # l'API Expo accepte 100 messages par requête
        r = httpx.post("https://exp.host/--/api/v2/push/send", json=messages[i:i + 100], timeout=30,
                       headers={"Accept": "application/json", "Content-Type": "application/json"})
        r.raise_for_status()
        sent += sum(1 for d in r.json().get("data", []) if d.get("status") == "ok")
    return sent
