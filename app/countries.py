"""Les 54 pays d'Afrique : nom, région, communautés économiques, monnaie, langue des avis."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Country:
    code: str
    fr: str
    en: str
    region: str  # ouest | centre | est | australe | nord
    blocs: tuple[str, ...]
    currency: str
    lang: str  # langue principale des avis : fr | en | pt | ar | es


_C = [
    # Afrique de l'Ouest
    ("BJ", "Bénin", "Benin", "ouest", ("UEMOA", "CEDEAO"), "XOF", "fr"),
    ("BF", "Burkina Faso", "Burkina Faso", "ouest", ("UEMOA", "AES"), "XOF", "fr"),
    ("CI", "Côte d'Ivoire", "Côte d'Ivoire", "ouest", ("UEMOA", "CEDEAO"), "XOF", "fr"),
    ("GW", "Guinée-Bissau", "Guinea-Bissau", "ouest", ("UEMOA", "CEDEAO"), "XOF", "pt"),
    ("ML", "Mali", "Mali", "ouest", ("UEMOA", "AES"), "XOF", "fr"),
    ("NE", "Niger", "Niger", "ouest", ("UEMOA", "AES"), "XOF", "fr"),
    ("SN", "Sénégal", "Senegal", "ouest", ("UEMOA", "CEDEAO"), "XOF", "fr"),
    ("TG", "Togo", "Togo", "ouest", ("UEMOA", "CEDEAO"), "XOF", "fr"),
    ("CV", "Cap-Vert", "Cabo Verde", "ouest", ("CEDEAO",), "CVE", "pt"),
    ("GM", "Gambie", "Gambia", "ouest", ("CEDEAO",), "GMD", "en"),
    ("GH", "Ghana", "Ghana", "ouest", ("CEDEAO",), "GHS", "en"),
    ("GN", "Guinée", "Guinea", "ouest", ("CEDEAO",), "GNF", "fr"),
    ("LR", "Liberia", "Liberia", "ouest", ("CEDEAO",), "LRD", "en"),
    ("NG", "Nigeria", "Nigeria", "ouest", ("CEDEAO",), "NGN", "en"),
    ("SL", "Sierra Leone", "Sierra Leone", "ouest", ("CEDEAO",), "SLE", "en"),
    ("MR", "Mauritanie", "Mauritania", "ouest", ("UMA",), "MRU", "ar"),
    # Afrique centrale
    ("CM", "Cameroun", "Cameroon", "centre", ("CEMAC", "CEEAC"), "XAF", "fr"),
    ("CF", "Centrafrique", "Central African Republic", "centre", ("CEMAC", "CEEAC"), "XAF", "fr"),
    ("CG", "Congo", "Republic of the Congo", "centre", ("CEMAC", "CEEAC"), "XAF", "fr"),
    ("GA", "Gabon", "Gabon", "centre", ("CEMAC", "CEEAC"), "XAF", "fr"),
    ("GQ", "Guinée équatoriale", "Equatorial Guinea", "centre", ("CEMAC", "CEEAC"), "XAF", "es"),
    ("TD", "Tchad", "Chad", "centre", ("CEMAC", "CEEAC"), "XAF", "fr"),
    ("CD", "RD Congo", "DR Congo", "centre", ("CEEAC", "SADC", "EAC"), "CDF", "fr"),
    ("ST", "Sao Tomé-et-Principe", "São Tomé and Príncipe", "centre", ("CEEAC",), "STN", "pt"),
    ("BI", "Burundi", "Burundi", "centre", ("EAC", "CEEAC", "COMESA"), "BIF", "fr"),
    ("RW", "Rwanda", "Rwanda", "centre", ("EAC", "CEEAC", "COMESA"), "RWF", "en"),
    ("AO", "Angola", "Angola", "centre", ("SADC", "CEEAC"), "AOA", "pt"),
    # Afrique de l'Est et Corne
    ("KE", "Kenya", "Kenya", "est", ("EAC", "COMESA"), "KES", "en"),
    ("TZ", "Tanzanie", "Tanzania", "est", ("EAC", "SADC"), "TZS", "en"),
    ("UG", "Ouganda", "Uganda", "est", ("EAC", "COMESA"), "UGX", "en"),
    ("SS", "Soudan du Sud", "South Sudan", "est", ("EAC",), "SSP", "en"),
    ("SO", "Somalie", "Somalia", "est", ("EAC",), "SOS", "en"),
    ("ET", "Éthiopie", "Ethiopia", "est", ("COMESA",), "ETB", "en"),
    ("ER", "Érythrée", "Eritrea", "est", ("COMESA",), "ERN", "en"),
    ("DJ", "Djibouti", "Djibouti", "est", ("COMESA",), "DJF", "fr"),
    ("SD", "Soudan", "Sudan", "est", ("COMESA",), "SDG", "ar"),
    ("KM", "Comores", "Comoros", "est", ("COMESA", "SADC"), "KMF", "fr"),
    ("MG", "Madagascar", "Madagascar", "est", ("SADC", "COMESA"), "MGA", "fr"),
    ("MU", "Maurice", "Mauritius", "est", ("SADC", "COMESA"), "MUR", "en"),
    ("SC", "Seychelles", "Seychelles", "est", ("SADC", "COMESA"), "SCR", "en"),
    # Afrique australe
    ("ZA", "Afrique du Sud", "South Africa", "australe", ("SADC", "SACU"), "ZAR", "en"),
    ("BW", "Botswana", "Botswana", "australe", ("SADC", "SACU"), "BWP", "en"),
    ("LS", "Lesotho", "Lesotho", "australe", ("SADC", "SACU"), "LSL", "en"),
    ("SZ", "Eswatini", "Eswatini", "australe", ("SADC", "SACU"), "SZL", "en"),
    ("NA", "Namibie", "Namibia", "australe", ("SADC", "SACU"), "NAD", "en"),
    ("MZ", "Mozambique", "Mozambique", "australe", ("SADC",), "MZN", "pt"),
    ("MW", "Malawi", "Malawi", "australe", ("SADC", "COMESA"), "MWK", "en"),
    ("ZM", "Zambie", "Zambia", "australe", ("SADC", "COMESA"), "ZMW", "en"),
    ("ZW", "Zimbabwe", "Zimbabwe", "australe", ("SADC", "COMESA"), "ZWG", "en"),
    # Afrique du Nord
    ("MA", "Maroc", "Morocco", "nord", ("UMA",), "MAD", "fr"),
    ("DZ", "Algérie", "Algeria", "nord", ("UMA",), "DZD", "fr"),
    ("TN", "Tunisie", "Tunisia", "nord", ("UMA", "COMESA"), "TND", "fr"),
    ("LY", "Libye", "Libya", "nord", ("UMA", "COMESA"), "LYD", "ar"),
    ("EG", "Égypte", "Egypt", "nord", ("COMESA",), "EGP", "ar"),
]

COUNTRIES: dict[str, Country] = {c[0]: Country(*c) for c in _C}
REGIONS = {"ouest": "Afrique de l'Ouest", "centre": "Afrique centrale", "est": "Afrique de l'Est",
           "australe": "Afrique australe", "nord": "Afrique du Nord"}
BY_EN_NAME = {c.en.lower(): c.code for c in COUNTRIES.values()} | {
    "cote d'ivoire": "CI", "ivory coast": "CI", "congo, democratic republic of": "CD",
    "democratic republic of the congo": "CD", "congo, republic of": "CG", "congo": "CG", "gambia, the": "GM",
    "the gambia": "GM", "egypt, arab republic of": "EG", "cabo verde": "CV", "cape verde": "CV",
    "sao tome and principe": "ST", "eswatini": "SZ", "swaziland": "SZ", "tanzania": "TZ",
    "western and central africa": "", "eastern and southern africa": "", "africa": "",
}

assert len(COUNTRIES) == 54


def name(code: str) -> str:
    c = COUNTRIES.get(code)
    return c.fr if c else code


def zone_of(code: str) -> str:
    c = COUNTRIES.get(code)
    if not c:
        return "AFRIQUE"
    for bloc in ("UEMOA", "CEMAC", "EAC", "SADC", "CEDEAO", "COMESA", "UMA"):
        if bloc in c.blocs:
            return bloc
    return "AFRIQUE"


def code_from_name(text: str) -> str:
    return BY_EN_NAME.get((text or "").strip().lower(), "")
