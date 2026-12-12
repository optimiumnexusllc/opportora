"""Rapprochement appels d'offres ↔ profil de la PME (score de 0 à 100, avec raisons lisibles)."""
from __future__ import annotations

from datetime import UTC, datetime

from .countries import is_african
from .engines.analyzers import CATEGORIES
from .engines.base import normalize
from .fx import to_usd
from .models import Company, Tender

THRESHOLD = 40.0


def score(company: Company, tender: Tender) -> tuple[float, list[str]]:
    reasons: list[str] = []
    text = normalize(f"{tender.title} {tender.summary} {tender.raw_text[:4000]}")

    # 1. Exclusions et filtres bloquants
    for word in company.excluded_keywords or []:
        if normalize(word) and normalize(word) in text:
            return 0.0, [f"exclu : « {word} »"]
    if is_african(tender.country):
        if not company.target_countries:
            return 0.0, ["aucun pays cible choisi"]
        if tender.country not in company.target_countries:
            return 0.0, ["pays hors cible"]
    elif tender.country in ("", "XX"):
        pass  # avis multi-pays (bailleur) : jugé sur le secteur
    elif company.scope != "africa_world":  # marché hors d'Afrique : seulement si l'entreprise a choisi l'option monde
        return 0.0, ["marché hors d'Afrique"]
    foreign_bidder = tender.country != company.country  # l'entreprise soumissionne hors de son pays
    if foreign_bidder and tender.international is False:
        return 0.0, ["réservé aux entreprises nationales"]
    if tender.deadline and tender.deadline.replace(tzinfo=tender.deadline.tzinfo or UTC) < datetime.now(UTC):
        return 0.0, ["date limite dépassée"]
    if tender.amount_usd:  # comparaison en dollars : l'entreprise et le marché peuvent avoir des monnaies différentes
        lo, hi = to_usd(company.min_amount, company.currency), to_usd(company.max_amount, company.currency)
        if lo and tender.amount_usd < lo:
            return 0.0, ["montant sous le seuil"]
        if hi and tender.amount_usd > hi:
            return 0.0, ["montant au-dessus de la capacité"]

    s = 0.0
    # 2. Secteurs (catégories détectées par l'analyseur ou mots du secteur)
    for sector in company.sectors or []:
        if sector in (tender.categories or []):
            s += 45
            reasons.append(f"secteur {sector.replace('_', ' ')}")
        elif any(w in text for w in CATEGORIES.get(sector, [])):
            s += 30
            reasons.append(f"vocabulaire du secteur {sector}")
    # 3. Mots-clés libres de l'entreprise (plus forts dans le titre)
    title = normalize(tender.title)
    for kw in company.keywords or []:
        k = normalize(kw)
        if not k:
            continue
        if k in title:
            s += 25
            reasons.append(f"mot-clé « {kw} » dans l'objet")
        elif k in text:
            s += 12
            reasons.append(f"mot-clé « {kw} »")
    # 4. Bonus de proximité et d'urgence
    if tender.country == company.country:
        s += 8
        reasons.append("marché dans votre pays")
    elif tender.international:
        s += 6
        reasons.append("ouvert aux entreprises étrangères")
    elif foreign_bidder:
        s -= 5
        reasons.append("ouverture internationale à vérifier")
    if tender.local_partner and company.is_foreign:
        reasons.append("partenaire local conseillé")
    elif tender.zone == "INTERNATIONAL" or tender.source_id.startswith(("worldbank", "afdb", "ungm", "undp")):
        s += 3  # financement international : paiements plus sûrs
    if tender.deadline:
        days = (tender.deadline.replace(tzinfo=tender.deadline.tzinfo or UTC) - datetime.now(UTC)).days
        if 5 <= days <= 30:
            s += 5
            reasons.append(f"{days} jours pour préparer l'offre")
        elif days < 5:
            s -= 10
            reasons.append(f"délai court ({max(days, 0)} jours)")
    return max(0.0, min(100.0, s)), reasons


def is_match(company: Company, tender: Tender) -> tuple[bool, float, list[str]]:
    sc, reasons = score(company, tender)
    return sc >= THRESHOLD, sc, reasons
