"""Commandes d'exploitation (exécutées dans le conteneur par opportora).

    python -m app.manage create-admin admin@exemple.com [--country CI] [--company "Opérateur"]
    python -m app.manage reset-2fa utilisateur@exemple.com
    python -m app.manage revoke-sessions utilisateur@exemple.com
"""
from __future__ import annotations

import argparse
import secrets
import string
import sys

from sqlalchemy import select

from . import auth, billing
from .db import SessionLocal
from .models import Company, User
from .security import audit, hash_password


def _password() -> str:
    alphabet = string.ascii_letters + string.digits + "-_.!"
    return "".join(secrets.choice(alphabet) for _ in range(20))


def create_admin(email: str, country: str, company_name: str) -> int:
    email = email.lower().strip()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            user.is_admin = True
            db.commit()
            audit(db, "cli_promote_admin", user=user, target=email)
            print(f"✔ {email} est maintenant administrateur.")
            return 0
        pw = _password()
        company = Company(name=company_name, country=country, currency="XOF", language="fr", target_countries=[country],
                          notify_email=email)
        db.add(company)
        sub = billing.start_trial(company)
        sub.plan, sub.status = "entreprise", "active"
        db.add(sub)
        user = User(email=email, password_hash=hash_password(pw), full_name="Administrateur", company=company, is_admin=True)
        db.add(user)
        db.commit()
        audit(db, "cli_create_admin", user=user, target=email)
    print(f"✔ Administrateur créé : {email}")
    print(f"  Mot de passe provisoire : {pw}")
    print("  Connectez-vous, changez ce mot de passe et activez la double authentification (menu Sécurité) :")
    print("  la console /admin l'exige en production.")
    return 0


def user_action(email: str, action: str) -> int:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email.lower().strip()))
        if not user:
            print(f"✖ Utilisateur inconnu : {email}")
            return 1
        if action == "reset-2fa":
            user.totp_enabled, user.totp_secret_enc = False, ""
        auth.revoke_all_sessions(db, user)
        audit(db, f"cli_{action.replace('-', '_')}", user=user, target=email)
    print(f"✔ {action} : {email}")
    return 0


def notify_admin(subject: str, body: str) -> int:
    """Message à l'exploitant (bilan de santé, échec de mise à jour automatique), par e-mail."""
    from html import escape

    from .config import get_settings
    from .notify import send_email

    to = get_settings().admin_email
    html = "<pre style='font-family:ui-monospace,Menlo,monospace;font-size:13px'>" + escape(body[:20000]) + "</pre>"
    sent = send_email(to, subject[:200], html, text=body[:20000])
    print(f"✔ Message envoyé à {to}" if sent else "⚠ SMTP non configuré : message non envoyé")
    return 0


def health_report() -> int:
    """Indicateurs internes pour « opportora doctor » : une ligne clé=valeur par indicateur."""
    from datetime import UTC, datetime

    from sqlalchemy import func, select

    from .db import SessionLocal
    from .health import ai_status
    from .models import Company, Run, SourceHealth, Tender

    with SessionLocal() as db:
        last = db.scalar(select(func.max(Run.started_at)))
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        hours = round((datetime.now(UTC) - last).total_seconds() / 3600, 1) if last else -1
        failing = db.scalar(select(func.count(SourceHealth.source_id)).where(SourceHealth.consecutive_failures >= 3)) or 0
        print(f"last_run_hours={hours}")
        print(f"sources_failing={failing}")
        print(f"tenders={db.scalar(select(func.count(Tender.id))) or 0}")
        print(f"companies={db.scalar(select(func.count(Company.id))) or 0}")
    ai = ai_status()
    print(f"analyzer={ai['analyzer']}")
    print(f"agent={'on' if ai['agent'] else 'off'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="manage")
    sub = p.add_subparsers(dest="cmd", required=True)
    ca = sub.add_parser("create-admin")
    ca.add_argument("email")
    ca.add_argument("--country", default="CI")
    ca.add_argument("--company", default="Opérateur de la plateforme")
    for name in ("reset-2fa", "revoke-sessions"):
        sub.add_parser(name).add_argument("email")
    n = sub.add_parser("notify")
    n.add_argument("subject")
    n.add_argument("body", nargs="?", default="")
    sub.add_parser("health")
    a = p.parse_args(argv)
    if a.cmd == "create-admin":
        return create_admin(a.email, a.country.upper(), a.company)
    if a.cmd == "notify":
        return notify_admin(a.subject, a.body or sys.stdin.read())
    if a.cmd == "health":
        return health_report()
    return user_action(a.email, a.cmd)


if __name__ == "__main__":
    sys.exit(main())
