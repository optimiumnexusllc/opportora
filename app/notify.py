"""Envois : e-mail (SMTP), WhatsApp Cloud API, Telegram, notifications push (Expo).

Chaque envoi parle au nom de la marque de l'entreprise destinataire (nom, couleurs, expéditeur, domaine).
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from html import escape as e

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import BASE_DIR, get_settings
from .countries import country_name
from .i18n import translator
from .models import Company, Match

log = logging.getLogger("opportora.notify")
_env = Environment(loader=FileSystemLoader(BASE_DIR / "templates"), autoescape=select_autoescape())
_env.globals["country_name"] = country_name


def _readable(bg: str) -> str:
    from .branding import readable_on

    return readable_on(bg)


_env.globals["readable_on"] = _readable


def _brand(company: Company | None):
    from . import branding
    from .db import SessionLocal

    with SessionLocal() as db:
        return branding.brand_for_company(db, company)


def _layout(bv, lang: str, title: str, body_html: str) -> str:
    """Gabarit commun des e-mails transactionnels, aux couleurs de la marque."""
    return _env.get_template("email_layout.html").render(brand=bv, lang=lang, t=translator(lang), title=title,
                                                         body=body_html, settings=get_settings())


def render_email(company: Company, matches: list[Match], bv=None) -> str:
    bv = bv or _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    return _env.get_template("email_digest.html").render(company=company, matches=matches, settings=get_settings(),
                                                         brand=bv, lang=lang, t=translator(lang))


def render_text(company: Company, matches: list[Match], bv=None) -> str:
    bv = bv or _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    en = lang == "en"
    head = f"{len(matches)} tender(s) for" if en else f"{len(matches)} appel(s) d'offres pour"
    lines = [f"{bv.name} — {head} {company.name}", ""]
    for i, m in enumerate(matches, 1):
        t = m.tender
        dl = f" — {'deadline' if en else 'date limite'} {t.deadline:%d/%m/%Y}" if t.deadline else ""
        lines += [f"{i}. {t.title[:140]} ({country_name(t.country, lang)}{dl})", f"   {bv.base_url}/app/ao/{t.id}"]
    lines += ["", "Summary and full checklist in your account." if en else "Résumé et check-list complète dans votre espace."]
    return "\n".join(lines)


def _sender(bv) -> tuple[str, str]:
    s = get_settings()
    default_name, default_addr = parseaddr(s.smtp_from)
    if bv is None:
        return default_name or s.app_name, default_addr
    cfg = bv.cfg.email
    return (cfg.from_name or bv.name), (cfg.from_address or default_addr)


def single_address(value: str) -> str:
    """Une seule adresse e-mail valide, sinon chaîne vide. Une liste (« a@x, b@y ») ferait de la plateforme
    un relais d'envoi en masse ; un retour à la ligne permettrait d'injecter des en-têtes."""
    value = (value or "").strip()
    if not value or len(value) > 254 or any(c in value for c in ",;\r\n<>\"'") or " " in value:
        return ""
    try:
        from email_validator import EmailNotValidError, validate_email

        return validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError:
        return ""


def send_email(to: str, subject: str, html: str, bv=None, text: str = "", unsubscribe_url: str = "") -> bool:
    s = get_settings()
    to = single_address(to)
    subject = " ".join((subject or "").split())[:250]  # un retour à la ligne dans un nom ne casse pas l'en-tête
    if not (s.smtp_host and to):
        log.info("SMTP non configuré ou destinataire invalide — e-mail non envoyé")
        return False
    name, addr = _sender(bv)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, formataddr((name, addr)), to
    if bv is not None and bv.cfg.email.reply_to:
        msg["Reply-To"] = bv.cfg.email.reply_to
    if unsubscribe_url:  # désinscription en un clic : meilleure délivrabilité (Gmail, Yahoo)
        msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
    msg.set_content(text or "Ce message est au format HTML. / This message is in HTML format.")
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
        smtp.starttls(context=ssl.create_default_context())  # certificat du serveur SMTP vérifié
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
    # texte brut : un nom d'entreprise contenant * ou _ ne doit pas casser la mise en forme
    r = httpx.post(f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage",
                   json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True}, timeout=30)
    r.raise_for_status()
    return True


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


def _push_tokens(company: Company) -> list[str]:
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import DeviceToken, User

    with SessionLocal() as db:
        return list(db.scalars(select(DeviceToken.token).join(User, User.id == DeviceToken.user_id)
                               .where(User.company_id == company.id)))


def _fanout(company: Company, bv, subject: str, html: str, text: str, push_body: str, data: dict) -> dict:
    feats = bv.cfg.features
    out = {}
    unsubscribe = f"{bv.base_url}/app/profil"
    for channel, enabled, fn in (
        ("email", True, lambda: send_email(company.notify_email, subject, html, bv, text, unsubscribe)),
        ("whatsapp", feats.whatsapp, lambda: send_whatsapp(company.notify_whatsapp, text)),
        ("telegram", feats.telegram, lambda: send_telegram(company.notify_telegram_chat, text)),
        ("push", feats.mobile_app, lambda: send_push(_push_tokens(company), subject, push_body, data)),
    ):
        if not enabled:
            continue
        try:
            out[channel] = fn()
        except Exception as exc:  # noqa: BLE001 - un canal en panne n'empêche pas les autres
            log.exception("échec %s pour %s", channel, company.name)
            out[channel] = f"erreur: {exc}"
    return out


def deliver(company: Company, matches: list[Match]) -> dict:
    """Alerte quotidienne : les nouveaux appels d'offres pertinents."""
    if not matches:
        return {}
    bv = _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    subject = translator(lang)("email_subject", app=bv.name, n=len(matches))
    first = matches[0].tender
    push_body = first.title if len(matches) == 1 else f"{first.title} (+{len(matches) - 1})"
    return _fanout(company, bv, subject, render_email(company, matches, bv), render_text(company, matches, bv),
                   push_body, {"tender_id": first.id})


def deliver_deadline_reminder(company: Company, matches: list[Match]) -> dict:
    """Rappel : appels d'offres suivis dont la date limite approche."""
    if not matches:
        return {}
    bv = _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    t = translator(lang)
    rows = "".join(
        f"<tr><td style='padding:8px 0;border-bottom:1px solid #DCE1E8'><a href='{bv.base_url}/app/ao/{m.tender.id}'>"
        f"{e(m.tender.title)}</a></td><td style='padding:8px 0 8px 16px;border-bottom:1px solid #DCE1E8;white-space:nowrap;"
        f"color:{bv.cfg.theme.danger};font-weight:700'>{m.tender.deadline:%d/%m/%Y}</td></tr>" for m in matches)
    body = f"<p>{t('reminder_intro', n=len(matches))}</p><table role='presentation' style='width:100%;border-collapse:collapse'>{rows}</table>"
    subject = t("reminder_subject", app=bv.name, n=len(matches))
    text = "\n".join([t("reminder_intro", n=len(matches)), ""] + [
        f"- {m.tender.title[:120]} — {m.tender.deadline:%d/%m/%Y} — {bv.base_url}/app/ao/{m.tender.id}" for m in matches])
    first = matches[0].tender
    return _fanout(company, bv, subject, _layout(bv, lang, subject, body), text, first.title, {"tender_id": first.id})


def send_trial_reminder(company: Company, days_left: int) -> bool:
    bv = _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    t = translator(lang)
    subject = t("trial_mail_subject", app=bv.name, days=days_left)
    body = (f"<p>{t('trial_mail_body', days=days_left)}</p>"
            f"<p><a href='{bv.base_url}/app/abonnement' style='display:inline-block;background:{bv.cfg.theme.primary};"
            f"color:#fff;padding:12px 18px;border-radius:6px;text-decoration:none;font-weight:700'>{t('choose_plan')}</a></p>")
    return send_email(company.notify_email, subject, _layout(bv, lang, subject, body), bv,
                      f"{t('trial_mail_body', days=days_left)}\n{bv.base_url}/app/abonnement")


def send_partner_request(sender, user, target, tender, message: str) -> bool:
    """Prévient l'entreprise contactée. Ses coordonnées ne sont jamais montrées : c'est elle qui répond."""
    bv = _brand(target)
    lang = bv.lang_ok(target.language or "fr")
    t = translator(lang)
    subject = t("partner_mail_subject", app=bv.name, company=sender.name)
    contact = f"{e(user.full_name or '')} &lt;{e(user.email)}&gt;"
    if sender.website.startswith("https://"):
        contact += f" — <a href='{e(sender.website)}'>{e(sender.website)}</a>"
    parts = [
        f"<p>{t('partner_mail_intro', company=e(sender.name), country=e(country_name(sender.country, lang)))}</p>",
        f"<p><strong>{t('partner_offer')}</strong> {e(sender.partnership_offer or '—')}</p>",
        f"<p><strong>Message :</strong> {e(message)}</p>" if message else "",
        (f"<p><strong>{t('tender')} :</strong> <a href='{bv.base_url}/app/ao/{tender.id}'>{e(tender.title)}</a></p>"
         if tender else ""),
        f"<p><strong>Contact :</strong> {contact}</p>",
        f"<p style='font-size:13px;color:#5B6478'>{t('partner_mail_footer')} {bv.base_url}/app/partenaires</p>",
    ]
    return send_email(target.notify_email, subject, _layout(bv, lang, subject, "".join(parts)), bv)


def send_partner_accepted(requester, accepter, consortium_id: int | None) -> bool:
    """Prévient l'entreprise qui avait proposé le groupement. Les noms sont échappés : un nom d'entreprise
    ne peut pas injecter de lien ou de mise en forme dans un e-mail aux couleurs de la plateforme."""
    bv = _brand(requester)
    lang = bv.lang_ok(requester.language or "fr")
    en = lang == "en"
    subject = (f"{accepter.name} accepted your partnership proposal" if en
               else f"{accepter.name} accepte votre proposition de groupement")
    link = f"{bv.base_url}/app/groupements/{consortium_id}" if consortium_id else f"{bv.base_url}/app/partenaires"
    body = (f"<p><strong>{e(accepter.name)}</strong> "
            f"{'accepted your request.' if en else 'a accepté votre demande.'}</p>"
            f"<p><a href='{link}'>{'Open the joint venture workspace' if en else 'Ouvrir l’espace de groupement'}</a></p>")
    return send_email(requester.notify_email, subject, _layout(bv, lang, subject, body), bv, f"{subject}\n{link}")


def send_password_reset(user, token: str) -> bool:
    bv = _brand(user.company)
    lang = bv.lang_ok(user.company.language if user.company else "fr")
    t = translator(lang)
    link = f"{bv.base_url}/reinitialiser?token={token}"
    subject = t("reset_mail_subject", app=bv.name)
    body = (f"<p>{t('reset_mail_body')}</p><p><a href='{link}'>{link}</a></p>"
            f"<p style='font-size:13px;color:#5B6478'>{t('reset_mail_ignore')}</p>")
    return send_email(user.email, subject, _layout(bv, lang, subject, body), bv, f"{t('reset_mail_body')}\n{link}")


def send_vault_reminder(company: Company, docs: list) -> bool:
    """Pièces du coffre-fort qui expirent dans les 15 jours."""
    from .vault import kind_label

    bv = _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    t = translator(lang)
    subject = t("vault_mail_subject", app=bv.name, n=len(docs))
    items = "".join(f"<li>{e(kind_label(d.kind, lang))} — {d.expires_at:%d/%m/%Y}</li>" for d in docs)
    body = f"<p>{t('vault_mail_body')}</p><ul>{items}</ul><p><a href='{bv.base_url}/app/coffre'>{t('nav_vault')}</a></p>"
    text = t("vault_mail_body") + "\n" + "\n".join(f"- {kind_label(d.kind, lang)} : {d.expires_at:%d/%m/%Y}" for d in docs)
    return send_email(company.notify_email, subject, _layout(bv, lang, subject, body), bv, text)


def send_plan_alert(company: Company, matches: list) -> bool:
    """Alerte anticipée : marchés inscrits aux plans de passation, avant la publication de l'avis."""
    from .countries import country_name as cn

    bv = _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    t = translator(lang)
    subject = t("plans_mail_subject", app=bv.name, n=len(matches))
    rows = "".join(
        f"<tr><td style='padding:8px 0;border-bottom:1px solid #DCE1E8'><strong>{e(m.plan.title[:160])}</strong><br>"
        f"<span style='color:#5B6478;font-size:13px'>{e(m.plan.buyer)} — {e(cn(m.plan.country, lang))}</span></td>"
        f"<td style='padding:8px 0 8px 16px;border-bottom:1px solid #DCE1E8;white-space:nowrap'>"
        f"{m.plan.planned_launch:%m/%Y}</td></tr>" if m.plan.planned_launch else
        f"<tr><td style='padding:8px 0;border-bottom:1px solid #DCE1E8' colspan='2'><strong>{e(m.plan.title[:160])}</strong></td></tr>"
        for m in matches[:15])
    body = (f"<p>{t('plans_mail_intro', n=len(matches))}</p><table role='presentation' style='width:100%;border-collapse:collapse'>{rows}</table>"
            f"<p><a href='{bv.base_url}/app/prevus'>{t('nav_plans')}</a></p>")
    text = t("plans_mail_intro", n=len(matches)) + "\n" + "\n".join(f"- {m.plan.title[:120]}" for m in matches[:15])
    return send_email(company.notify_email, subject, _layout(bv, lang, subject, body), bv, text)


def send_bond_request(req, token: str) -> bool:
    """Demande de cotation envoyée au partenaire (banque, assureur) avec un lien de réponse sécurisé."""
    company, tender, p = req.company, req.tender, req.provider
    bv = _brand(company)
    link = f"{bv.base_url}/caution/{token}"
    subject = f"{bv.name} : demande de caution de soumission — {company.name}"
    amount = f"{req.amount:,.0f}".replace(",", " ")
    body = (f"<p>Bonjour,</p><p><strong>{e(company.name)}</strong> sollicite une caution de soumission auprès de "
            f"{e(p.name)}.</p><ul><li>Montant : <strong>{amount} {e(req.currency)}</strong></li>"
            f"<li>Durée de validité : {req.validity_days} jours</li><li>Appel d'offres : {e(tender.title[:200])}"
            f"{' (' + e(tender.reference) + ')' if tender.reference else ''}</li><li>Acheteur : {e(tender.buyer or '—')}</li></ul>"
            f"{'<p>Message : ' + e(req.message) + '</p>' if req.message else ''}"
            f"<p><a href='{link}'>Répondre à la demande</a> (lien personnel, valable 30 jours).</p>")
    return send_email(p.contact_email, subject, _layout(bv, "fr", subject, body), bv,
                      f"{company.name} sollicite une caution de soumission de {amount} {req.currency}. Répondre : {link}")


def send_bond_update(req) -> bool:
    """Prévient l'entreprise qu'un partenaire a répondu."""
    company = req.company
    bv = _brand(company)
    lang = bv.lang_ok(company.language or "fr")
    t = translator(lang)
    subject = t("bond_mail_subject", app=bv.name, provider=req.provider.name)
    body = f"<p>{t('bond_mail_' + req.status, provider=e(req.provider.name))}</p><p><a href='{bv.base_url}/app/cautions'>{t('nav_bonds')}</a></p>"
    return send_email(company.notify_email, subject, _layout(bv, lang, subject, body), bv)
