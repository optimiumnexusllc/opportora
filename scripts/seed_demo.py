"""Crée une entreprise de démonstration et quelques appels d'offres fictifs (pour tester l'interface).

    python -m scripts.seed_demo   →  connexion : demo@sikatenders.com / Demo-SikaTenders-2027
"""
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app import billing
from app.auth import hash_password
from app.db import SessionLocal, init_db
from app.engines.base import RawTender
from app.models import Company, User
from app.pipeline import match_and_deliver, store_and_analyze

D = lambda n: datetime.now(UTC) + timedelta(days=n)  # noqa: E731

DEMO = [
    RawTender("demo", "CI", "UEMOA", "[DÉMO] Acquisition de serveurs, ordinateurs et équipements réseau pour un centre hospitalier",
              url="https://exemple.invalid/ao/1", reference="DEMO/AONO/001/2027", buyer="Centre hospitalier (exemple)",
              deadline=D(18), amount=46_000_000,
              text="Caution de soumission de 900 000 FCFA. Lettre de soumission, RCCM, attestation de régularité fiscale, "
                   "attestation CNPS, quittance d'achat du DAO, BPU, DQE, références de marchés similaires."),
    RawTender("demo", "SN", "UEMOA", "[DÉMO] Fourniture et installation de kits solaires photovoltaïques dans 12 écoles",
              url="https://exemple.invalid/ao/2", deadline=D(25), amount=120_000_000,
              text="Offre technique et méthodologie, planning d'exécution, liste du matériel, agrément du secteur."),
    RawTender("demo", "CI", "UEMOA", "[DÉMO] Câblage réseau et maintenance informatique des directions régionales",
              url="https://exemple.invalid/ao/3", deadline=D(9), amount=18_500_000, text="Demande de cotation."),
]


def main():
    init_db()
    with SessionLocal() as db:
        if not db.scalar(select(User).where(User.email == "demo@sikatenders.com")):
            c = Company(name="Demo Informatique SARL", country="CI", sectors=["informatique", "energie"],
                        keywords=["réseau", "serveur"], target_countries=["CI", "SN"], notify_email="")
            db.add_all([c, billing.start_trial(c),
                        User(email="demo@sikatenders.com", password_hash=hash_password("Demo-SikaTenders-2027"), company=c)])
            db.commit()
        tenders = asyncio.run(store_and_analyze(db, DEMO))
        print(match_and_deliver(db, tenders, send=False))


if __name__ == "__main__":
    main()
