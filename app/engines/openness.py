"""Un marché est-il ouvert aux entreprises étrangères ? Faut-il un partenaire local ?

Règles prudentes : en cas de doute on renvoie None (« à vérifier ») plutôt que d'affirmer.
"""
from __future__ import annotations

import re

from .base import normalize

INTERNATIONAL = re.compile(
    r"appel d.offres? international|\baoi\b|\baooi\b|\baoio\b|international competitive (bidding|procurement)|"
    r"\bicb\b|request for bids? .{0,40}international|open international|international (open )?(tender|bidding|competition)|"
    r"ouvert a tous les (candidats|soumissionnaires) eligibles|open to all eligible (bidders|firms|consultants)|"
    r"concurso (publico )?internacional|consultants? (firms? )?from (all )?eligible (source )?countries|"
    r"eligible (source )?countries as defined"
)
# Publicité nationale : la participation étrangère n'est pas interdite pour autant → « à vérifier »
NATIONAL_HINT = re.compile(
    r"appel d.offres? national|\baon\b|\baono\b|\baonr\b|national competitive (bidding|procurement)|\bncb\b|"
    r"request for (bids|quotations?) .{0,30}national|concurso (publico )?nacional"
)
# Réserve explicite aux entreprises nationales → exclu pour les étrangers
NATIONAL_ONLY = re.compile(
    r"reserve aux (entreprises|societes|pme) (de droit )?(local|national|[a-z]+ais|[a-z]+ien)|"
    r"(entreprises|societes) de droit (camerounais|ivoirien|senegalais|burkinabe|malien|beninois|togolais|nigerien|"
    r"gabonais|congolais|tchadien|guineen|marocain|tunisien|algerien)|"
    r"restricted to (local|citizen|national)|citizen contractors|reserved for (local|national|youth|women|citizen)|"
    r"only (local|national|citizen|registered local) (firms|companies|contractors|suppliers)"
)
LOCAL_PARTNER = re.compile(
    r"groupement|joint.venture|\bjv\b|co-?traitance|sous-?traitan\w* (local|nationa)|local (content|partner|subcontract)|"
    r"contenu local|preference (nationale|locale|domestic)|domestic preference|margin of preference|marge de preference|"
    r"association avec (une|des) entreprises? (locale|nationale)s?|consorcio"
)


def international_status(text: str, source_international: bool = False) -> bool | None:
    """True = ouvert aux étrangers ; False = réservé aux nationaux ; None = à vérifier."""
    t = normalize(text)
    if NATIONAL_ONLY.search(t) and not INTERNATIONAL.search(t):
        return False
    if INTERNATIONAL.search(t):
        return True
    if NATIONAL_HINT.search(t):
        return None
    return True if source_international else None


def needs_local_partner(text: str) -> bool:
    return bool(LOCAL_PARTNER.search(normalize(text)))


# Pièces et démarches supplémentaires quand on soumissionne depuis l'étranger
FOREIGN_EXTRAS = [
    ("Documents de la société légalisés ou apostillés, avec traduction officielle si la langue diffère de celle du dossier",
     "Company documents legalised or apostilled, with certified translation if the language differs"),
    ("Attestations fiscale et sociale du pays d'origine (équivalents acceptés à vérifier dans le dossier)",
     "Tax and social security certificates from your home country (check accepted equivalents)"),
    ("Caution de soumission émise ou confirmée par une banque agréée dans le pays acheteur (banque correspondante)",
     "Bid security issued or confirmed by a bank approved in the buyer's country (correspondent bank)"),
    ("Vérification de l'éligibilité de votre pays (règles du bailleur : Banque mondiale, BAD, UE…)",
     "Check your country's eligibility under the funder's rules (World Bank, AfDB, EU…)"),
    ("Compte sur la plateforme nationale de soumission en ligne, si elle est obligatoire",
     "Account on the national e-procurement platform, if mandatory"),
    ("Représentant ou domiciliation locale, si le dossier l'exige pour la signature du marché",
     "Local representative or registered address, if required to sign the contract"),
]
PARTNER_EXTRA = ("Accord de groupement / sous-traitance avec une entreprise locale (contenu local ou marge de préférence)",
                 "Joint-venture or subcontracting agreement with a local firm (local content or margin of preference)")


def foreign_extras(lang: str, with_partner: bool) -> list[str]:
    col = 1 if lang == "en" else 0
    items = [x[col] for x in FOREIGN_EXTRAS]
    if with_partner:
        items.insert(0, PARTNER_EXTRA[col])
    return items
