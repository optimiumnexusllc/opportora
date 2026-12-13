"""Captures d'écran de la documentation (docs/captures), reproductibles.

    make captures            # ou : python -m scripts.captures [--only accueil,admin] [--out docs/captures]

Le script crée une base SQLite temporaire, la remplit de données de démonstration (entreprises, appels d'offres,
coffre-fort, marchés prévus, attributions, cautions, groupement, marque blanche…), lance la plateforme sur un port
local, se connecte avec un navigateur Chromium piloté par Playwright et photographie chaque écran.
Aucune donnée réelle n'est utilisée ; aucun service externe n'est appelé (analyse par règles hors ligne).

Prérequis : pip install playwright && playwright install chromium (ou un Chrome installé : variable CHROME).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import pathlib
import shutil
import socket
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORK = pathlib.Path(tempfile.mkdtemp(prefix="opportora-captures-"))
PORT = int(os.environ.get("CAPTURES_PORT", "8765"))
BASE = f"http://localhost:{PORT}"

# La configuration doit être en place avant le premier import de l'application.
os.environ.update({
    "OPP_DATABASE_URL": f"sqlite:///{WORK / 'captures.db'}",
    "OPP_ANALYZER_MODE": "rules",
    "OPP_ENVIRONMENT": "development",
    "OPP_BASE_URL": BASE,
    "OPP_ADMIN_REQUIRE_2FA": "false",
    "OPP_SECRET_KEY": "captures-" + "x" * 48,
    "OPP_REDIS_URL": "",
})
os.chdir(WORK)  # aucun fichier .env du poste de travail n'est lu
sys.path.insert(0, str(ROOT))

DEMO_EMAIL, DEMO_PASSWORD = "demo@opportora.com", "Demo-Opportora-2027"
ADMIN_EMAIL, ADMIN_PASSWORD = "admin@opportora.com", "Admin-Opportora-2027"
D = lambda n: datetime.now(UTC) + timedelta(days=n)  # noqa: E731


def _pdf(title: str) -> bytes:
    """PDF minimal valide (une page), pour les pièces du coffre-fort."""
    text = title.replace("(", "").replace(")", "")
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


TENDERS = [
    ("CI", "UEMOA", "Acquisition de serveurs, ordinateurs et équipements réseau pour le Centre hospitalier universitaire",
     "Centre hospitalier universitaire de Cocody", "AONO/2027/014", 18, 146_000_000, "XOF",
     "Appel d'offres ouvert national. Caution de soumission de 2 900 000 FCFA, validité des offres 90 jours. "
     "Chiffre d'affaires annuel moyen d'au moins 250 000 000 FCFA sur les trois dernières années. "
     "Au moins deux marchés similaires au cours des cinq dernières années. Pièces : lettre de soumission, RCCM, "
     "attestation de régularité fiscale, attestation CNPS, attestation de non-faillite, attestation bancaire, "
     "quittance d'achat du DAO, bordereau des prix unitaires, devis quantitatif, références de marchés similaires, "
     "CV du personnel clé."),
    ("SN", "UEMOA", "Fourniture et installation de kits solaires photovoltaïques dans 40 écoles rurales",
     "Agence sénégalaise d'électrification rurale", "ASER/AOI/2027/03", 25, 320_000_000, "XOF",
     "Appel d'offres international ouvert. Le groupement est autorisé. Caution de soumission de 2 % du montant. "
     "Offre technique, méthodologie, planning d'exécution, agrément du secteur de l'énergie, attestation fiscale."),
    ("CI", "UEMOA", "Câblage réseau et maintenance informatique des directions régionales",
     "Ministère de l'Économie numérique", "DRP/2027/088", 9, 38_500_000, "XOF",
     "Demande de renseignements et de prix. Attestation de régularité fiscale, attestation CNPS, RCCM."),
    ("CM", "CEMAC", "Déploiement d'un système d'information de gestion des marchés publics",
     "Agence de régulation des marchés publics", "ARMP/AOI/2027/02", 32, 410_000_000, "XAF",
     "Appel d'offres international. Financement Banque mondiale. Expérience de trois projets similaires."),
    ("KE", "EAC", "Supply and installation of ICT equipment for county health facilities",
     "Ministry of Health, Kenya", "MOH/ICT/2027/07", 21, 64_000_000, "KES",
     "Open national tender. Tender security of KES 1,200,000. Tax compliance certificate, NSSF, CR12."),
    ("BJ", "UEMOA", "Travaux d'extension du réseau de fibre optique métropolitain",
     "Société béninoise d'infrastructures numériques", "SBIN/AOO/2027/05", 14, 870_000_000, "XOF",
     "Appel d'offres ouvert. Chiffre d'affaires minimum 1 milliard FCFA. Caution de 15 000 000 FCFA."),
]

PLANS = [
    ("CI", "Ministère de la Santé", "Équipement informatique de 12 centres de santé", "AON", 95_000_000, 40),
    ("CI", "Direction générale des impôts", "Renouvellement du parc de serveurs et stockage", "AOO", 210_000_000, 75),
    ("SN", "Ministère de l'Éducation", "Fourniture d'ordinateurs portables pour les lycées", "AOI", 480_000_000, 55),
    ("CI", "Port autonome d'Abidjan", "Vidéosurveillance et contrôle d'accès du terminal", "AOO", 160_000_000, 95),
    ("SN", "Agence de l'informatique de l'État", "Extension du centre de données national", "AOI", 900_000_000, 120),
]

AWARDS = [
    ("Acquisition de serveurs et équipements réseau, CHU de Treichville", "Centre hospitalier universitaire de Cocody",
     "Ivoire Systèmes SA", 132_000_000, -120),
    ("Fourniture d'équipements informatiques pour les hôpitaux régionaux", "Ministère de la Santé",
     "Abidjan Data Services", 88_500_000, -210),
    ("Équipement réseau et serveurs, Centre hospitalier universitaire", "Centre hospitalier universitaire de Cocody",
     "Demo Informatique SARL", 121_000_000, -400),
    ("Fourniture de matériel informatique, directions régionales", "Ministère de l'Économie numérique",
     "Technologies Lagunaires", 41_200_000, -60),
    ("Maintenance du réseau informatique central", "Ministère de l'Économie numérique", "Ivoire Systèmes SA",
     29_800_000, -300),
    ("Postes de travail et onduleurs, hôpital général", "Centre hospitalier universitaire de Cocody",
     "Abidjan Data Services", 57_300_000, -500),
]


def seed() -> dict:
    """Remplit la base de démonstration. Renvoie les identifiants utiles aux captures."""
    from sqlalchemy import select

    from app import billing, consortia, vault
    from app.auth import hash_password
    from app.awards import AwardRow
    from app.awards import save as save_awards
    from app.branding import ensure_default_brand
    from app.db import SessionLocal, init_db
    from app.engines.base import RawTender
    from app.models import (
        BondProvider,
        BondRequest,
        Brand,
        BrandDomain,
        Company,
        ConsortiumMessage,
        ConsortiumTask,
        Draft,
        PartnerRequest,
        Payment,
        Run,
        SourceHealth,
        Tender,
        User,
    )
    from app.pipeline import match_and_deliver, store_and_analyze
    from app.plans import PlanRow, import_rows, match_plans

    init_db()
    ids: dict = {}
    with SessionLocal() as db:
        default = ensure_default_brand(db)

        def company(name, country, **kw):
            c = Company(name=name, country=country, notify_email="", **kw)
            db.add_all([c, billing.start_trial(c)])
            return c

        demo = company("Demo Informatique SARL", "CI", sectors=["informatique", "energie"],
                       keywords=["réseau", "serveur", "informatique", "solaire"], target_countries=["CI", "SN", "CM", "BJ", "KE"],
                       currency="XOF", annual_turnover=310_000_000, years_in_business=9, similar_contracts=3, staff_count=42,
                       open_to_partnership=True, rccm="CI-ABJ-2017-B-12345",
                       partnership_offer="Intégrateur réseau et serveurs, 9 ans d'expérience en milieu hospitalier.")
        partners = [
            company("Solaria Energy GmbH", "DE", sectors=["energie"], open_to_partnership=True, currency="EUR",
                    partnership_offer="Fabricant allemand de kits solaires, cherche un intégrateur en Afrique de l'Ouest."),
            company("Dakar Solaire SARL", "SN", sectors=["energie", "btp"], open_to_partnership=True,
                    partnership_offer="Installateur photovoltaïque agréé, 120 sites réalisés au Sénégal."),
            company("Douala Tech Services", "CM", sectors=["informatique"], open_to_partnership=True, currency="XAF",
                    partnership_offer="Maintenance informatique et réseaux, présent dans les 10 régions du Cameroun."),
        ]
        # Abonnés payants (vue d'ensemble de l'administration)
        for i, (name, cc, plan, amount, cur, provider) in enumerate([
                ("Bâtir Abidjan SA", "CI", "pro", 35_000, "XOF", "cinetpay"),
                ("Lomé Fournitures", "TG", "essentiel", 15_000, "XOF", "cinetpay"),
                ("Accra BuildTech Ltd", "GH", "pro", 59, "USD", "paystack"),
                ("Nairobi Medical Supplies", "KE", "entreprise", 135, "USD", "paystack"),
                ("Lyon Ingénierie SAS", "FR", "entreprise", 125, "EUR", "stripe"),
                ("Yaoundé Conseil", "CM", "pro", 35_000, "XAF", "cinetpay"),
                ("Casablanca Systèmes", "MA", "pro", 59, "USD", "stripe")]):
            c = company(name, cc, sectors=["informatique"])
            db.flush()
            c.subscription.plan, c.subscription.status, c.subscription.current_period_end = plan, "active", D(20 + i)
            db.add(Payment(company_id=c.id, transaction_id=f"demo-{i}", plan=plan, amount=amount, currency=cur,
                           provider=provider, status="paid", created_at=datetime.now(UTC) - timedelta(days=3 + i)))
        db.flush()
        db.add_all([
            User(email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD), full_name="Awa Koné", company=demo),
            User(email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD), full_name="Esdras Dayiri",
                 company=demo, is_admin=True),
        ])
        db.commit()

        raws = [RawTender("demo", cc, zone, title, url=f"https://exemple.invalid/ao/{i}", reference=ref, buyer=buyer,
                          deadline=D(days), amount=amount, currency=cur, text=text)
                for i, (cc, zone, title, buyer, ref, days, amount, cur, text) in enumerate(TENDERS, 1)]
        tenders = asyncio.run(store_and_analyze(db, raws))
        match_and_deliver(db, tenders, send=False)
        main_tender = db.scalar(select(Tender).where(Tender.reference == "AONO/2027/014"))
        solar = db.scalar(select(Tender).where(Tender.reference == "ASER/AOI/2027/03"))
        ids["tender"], ids["solar"] = main_tender.id, solar.id

        # Coffre-fort : pièces à jour, une qui expire bientôt, une expirée
        for kind, issued, expires in [("registre_commerce", -900, None), ("identifiant_fiscal", -900, None),
                                      ("attestation_fiscale", -40, 50), ("attestation_sociale", -80, 10),
                                      ("non_faillite", -120, -30), ("attestation_bancaire", -20, 70),
                                      ("etats_financiers", -150, 215), ("references", -300, None),
                                      ("statuts", -1500, None), ("certification", -200, 895)]:
            vault.add_document(db, demo, kind, f"{kind}.pdf", _pdf(vault.kind_label(kind)), issued_at=D(issued),
                               expires_at=D(expires) if expires is not None else None)

        # Marchés prévus (plans de passation) rapprochés du profil
        for cc, buyer, title, method, amount, days in PLANS:
            import_rows(db, [PlanRow(title=title, buyer=buyer, method=method, amount=amount, launch=D(days))],
                        cc, "PPM 2027 (démonstration)")
        match_plans(db)

        # Attributions passées : prix de référence sur la fiche
        save_awards(db, "demo", [AwardRow(title=t, country="CI", buyer=b, supplier=s, supplier_country="CI",
                                          amount=a, currency="XOF", awarded_at=D(days), method="AON")
                                 for t, b, s, a, days in AWARDS])

        # Cautions de soumission : partenaires et une demande cotée
        bank = BondProvider(name="Banque Atlantique (démonstration)", kind="banque", countries=["CI", "SN", "BJ"],
                            contact_email="cautions@exemple.invalid", fee_pct=1.2, min_fee_usd=50, processing_days=2)
        insurer = BondProvider(name="Sahel Assurances (démonstration)", kind="assurance", countries=["CI", "SN"],
                               contact_email="caution@exemple.invalid", fee_pct=0.9, min_fee_usd=80, processing_days=3)
        db.add_all([bank, insurer])
        db.flush()
        db.add(BondRequest(company_id=demo.id, tender_id=main_tender.id, provider_id=bank.id, amount=2_900_000,
                           currency="XOF", status="cotee", quote_fee=45_000, token_hash="0" * 64, token_expires_at=D(10),
                           quote_conditions="Émission sous 48 h après accord, dépôt de garantie de 10 %."))

        # Groupement pour le marché solaire, avec un partenaire étranger et un partenaire local
        cons = consortia.create(db, demo, solar, solar.checklist_for("fr"))
        consortia.add_member(db, cons, partners[0], "membre")
        consortia.add_member(db, cons, partners[1], "sous_traitant")
        members = [demo.id, partners[0].id, partners[1].id]
        for i, task in enumerate(db.scalars(select(ConsortiumTask).where(ConsortiumTask.consortium_id == cons.id)
                                            .order_by(ConsortiumTask.id))):
            task.status = ["fait", "fait", "en_cours", "a_faire"][i % 4]
            task.assignee_company_id = members[i % 3]
        db.add_all([
            ConsortiumMessage(consortium_id=cons.id, company_id=partners[0].id,
                              text="Fiches techniques des kits et certificats IEC envoyés ce matin."),
            ConsortiumMessage(consortium_id=cons.id, company_id=demo.id,
                              text="Merci. Je prépare la lettre de soumission et l'accord de groupement."),
            PartnerRequest(from_company_id=partners[2].id, to_company_id=demo.id, tender_id=main_tender.id,
                           message="Nous pouvons assurer la maintenance sur site au Cameroun."),
        ])
        ids["consortium"] = cons.id

        # Rédaction assistée : lettre de soumission déjà préparée
        db.add(Draft(company_id=demo.id, tender_id=main_tender.id, kind="lettre_soumission", fields={
            "signatory_name": "Awa Koné", "signatory_title": "Gérante", "place": "Abidjan",
            "company_address": "Rue des Jardins, Cocody II Plateaux, Abidjan", "amount": "139 500 000",
            "currency": "XOF", "validity_days": "90", "delay": "60 jours", "lot": "", "attorney_name": "",
            "attorney_title": ""}))

        # Supervision des sources : historique réaliste
        now = datetime.now(UTC)
        for sid, count, fails, empty, engine, err, esc in [
            ("worldbank-africa", 214, 0, 0, "api", "", False), ("za-etenders", 96, 0, 0, "api", "", False),
            ("ci-sygomap", 31, 0, 0, "http", "", False), ("sn-marches", 18, 0, 0, "http", "", False),
            ("cm-armp", 0, 0, 2, "http", "", False), ("afdb", 27, 0, 0, "http", "", False),
            ("ke-ppip", 0, 3, 0, "browser", "Délai dépassé (30 s)", True), ("ungm", 44, 0, 0, "http", "", False),
            ("bj-sigmap", 12, 0, 0, "browser", "", False), ("ng-bpp", 0, 1, 0, "http", "HTTP 503", False),
            ("gh-ppa", 22, 0, 0, "http", "", False), ("tz-nest", 15, 0, 0, "api", "", False),
            ("ecowas", 6, 0, 0, "http", "", False), ("boad", 9, 0, 0, "http", "", False),
            ("ma-marches", 38, 0, 0, "http", "", False), ("eg-etenders", 0, 0, 1, "browser", "", False)]:
            db.merge(SourceHealth(source_id=sid, last_run_at=now - timedelta(hours=3),
                                  last_ok_at=now - timedelta(hours=3 if not fails else 75), last_count=count, total_runs=40,
                                  consecutive_failures=fails, consecutive_empty=empty, last_engine=engine,
                                  last_error=err, escalated=esc))
        for h in (75, 51, 27, 3):
            db.add(Run(started_at=now - timedelta(hours=h), finished_at=now - timedelta(hours=h) + timedelta(minutes=14),
                       stats={"collected": 520 + h, "new": 61 + h // 3, "matches": 140 + h, "companies_notified": 38}))

        # Marque blanche « Sahel Marchés », servie sur sahel.localhost
        sahel = Brand(slug="sahel", name="Sahel Marchés", config={
            "theme": {"ink": "#1B1B3A", "paper": "#FAF7F0", "surface": "#FFFFFF", "primary": "#7A1F2B",
                      "accent": "#8A6D00", "danger": "#B42318", "font": "manrope", "radius": 10,
                      "header_style": "ink", "logo_accent": "hel"},
            "content": {"tagline": {"fr": "La veille des marchés du Sahel", "en": "Sahel tender watch"},
                        "hero_title": {"fr": "Les marchés publics du Sahel, chaque matin.",
                                       "en": "Sahel public tenders, every morning."},
                        "hero_text": {"fr": "Mali, Burkina Faso, Niger, Sénégal, Tchad et Mauritanie : les avis de votre "
                                            "métier, résumés, avec la liste des pièces à fournir.",
                                      "en": "Mali, Burkina Faso, Niger, Senegal, Chad and Mauritania: the notices that "
                                            "fit your business, summarised, with the documents to submit."},
                        "support_email": "aide@sahel-marches.example"}})
        db.add(sahel)
        db.flush()
        db.add(BrandDomain(brand_id=sahel.id, domain="sahel.localhost", token="captures", verified_at=now))
        db.commit()
        ids["default_brand"] = default.slug
    return ids


def serve() -> None:
    import uvicorn

    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", PORT)) == 0:
                return
        time.sleep(0.1)
    raise SystemExit("La plateforme ne démarre pas.")


DESKTOP = {"viewport": {"width": 1360, "height": 880}, "device_scale_factor": 1}
PHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True}


def shots(ids: dict) -> list[tuple]:
    """(fichier, compte, adresse, format, élément à faire défiler en haut de l'écran)"""
    t, s = ids["tender"], ids["solar"]
    return [
        ("accueil", None, "/", DESKTOP, None),
        ("tarifs", None, "/", DESKTOP, "element:#tarifs"),
        ("inscription", None, "/inscription", DESKTOP, None),
        ("tableau-de-bord", "demo", "/app", DESKTOP, None),
        ("fiche-appel-offres", "demo", f"/app/ao/{t}", DESKTOP, None),
        ("decision", "demo", f"/app/ao/{t}", DESKTOP, "#decision"),
        ("coffre-fort", "demo", "/app/coffre", DESKTOP, None),
        ("marches-prevus", "demo", "/app/prevus", DESKTOP, None),
        ("attributions", "demo", "/app/attributions", DESKTOP, None),
        ("cautions", "demo", "/app/cautions", DESKTOP, None),
        ("groupement", "demo", f"/app/groupements/{ids['consortium']}", DESKTOP, None),
        ("redaction", "demo", f"/app/ao/{t}/redaction/lettre_soumission", DESKTOP, None),
        ("partenaires", "demo", f"/app/partenaires?tender={s}", DESKTOP, None),
        ("profil", "demo", "/app/profil", DESKTOP, None),
        ("abonnement", "demo", "/app/abonnement", DESKTOP, None),
        ("securite", "demo", "/app/securite", DESKTOP, None),
        ("admin", "admin", "/admin", DESKTOP, None),
        ("admin-sources", "admin", "/admin/sources", DESKTOP, None),
        ("admin-entreprises", "admin", "/admin/entreprises", DESKTOP, None),
        ("marques", "admin", "/admin/marques", DESKTOP, None),
        ("marque-theme", "admin", "/admin/marques/sahel?tab=theme", DESKTOP, None),
        ("marque-sahel-accueil", None, f"http://sahel.localhost:{PORT}/", DESKTOP, None),
        ("mobile-tableau-de-bord", "demo", "/app", PHONE, None),
        ("mobile-fiche", "demo", f"/app/ao/{t}", PHONE, "#decision"),
    ]


async def capture(out: pathlib.Path, only: set[str], ids: dict) -> list[str]:
    from playwright.async_api import async_playwright

    done: list[str] = []
    chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    async with async_playwright() as p:
        # boutons de fichier et formats de date du navigateur en français
        opts = {"args": ["--lang=fr-FR"], "env": {**os.environ, "LANG": "fr_FR.UTF-8", "LANGUAGE": "fr_FR:fr"}}
        browser = await (p.chromium.launch(executable_path=chrome, **opts) if chrome else p.chromium.launch(**opts))
        sessions: dict[tuple, object] = {}

        async def context(account, fmt):
            key = (account, fmt is PHONE)
            if key not in sessions:
                ctx = await browser.new_context(locale="fr-FR", timezone_id="Africa/Abidjan",
                                                color_scheme="light", reduced_motion="reduce", **fmt)
                if account:
                    page = await ctx.new_page()
                    await page.goto(f"{BASE}/connexion")
                    email, pwd = (DEMO_EMAIL, DEMO_PASSWORD) if account == "demo" else (ADMIN_EMAIL, ADMIN_PASSWORD)
                    await page.fill("#email", email)
                    await page.fill("#password", pwd)
                    async with page.expect_navigation():
                        await page.click("form button[type=submit], form .btn")
                    await page.close()
                sessions[key] = ctx
            return sessions[key]

        for name, account, path, fmt, anchor in shots(ids):
            if only and name not in only:
                continue
            ctx = await context(account, fmt)
            page = await ctx.new_page()
            url = path if path.startswith("http") else BASE + path
            resp = await page.goto(url, wait_until="networkidle")
            if not resp or resp.status >= 400 or "/connexion" in page.url and account:
                raise SystemExit(f"{name} : {url} → {resp.status if resp else 'aucune réponse'} ({page.url})")
            await page.evaluate("document.fonts.ready")
            if anchor and anchor.startswith("element:"):
                await page.locator(anchor[8:]).screenshot(path=str(out / f"{name}.png"))
            elif anchor:
                await page.evaluate("(s) => { const e = document.querySelector(s); if (e) { e.scrollIntoView();"
                                    " window.scrollBy(0, -16); } }", anchor)
            if not (anchor or "").startswith("element:"):
                await page.wait_for_timeout(150)
                await page.screenshot(path=str(out / f"{name}.png"))
            await page.close()
            done.append(name)
            print(f"  ✔ {name}.png")
        await browser.close()
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "captures"))
    ap.add_argument("--only", default="", help="noms séparés par des virgules")
    a = ap.parse_args()
    out = pathlib.Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        ids = seed()
        serve()
        done = asyncio.run(capture(out, {x for x in a.only.split(",") if x}, ids))
        print(f"{len(done)} captures dans {out}")
    finally:
        shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
