"""Analyseurs : produisent pour chaque avis un résumé et la check-list des pièces à fournir.

- RulesAnalyzer    : hors ligne, sans clé, par règles (toujours disponible, sert de filet de sécurité)
- LLMAnalyzer      : LLM compatible OpenAI (OpenAI, DeepSeek, Mistral, Ollama...)
- DeerFlowAnalyzer : agent DeerFlow 2.x (https://github.com/bytedance/deer-flow, MIT) via son Gateway HTTP.
                     Il peut lire le DAO complet, chercher l'avis d'origine et croiser les informations.
"""
from __future__ import annotations

import json
import re

import httpx

from ..config import get_settings
from ..countries import COUNTRIES
from .base import Analysis, RawTender, normalize
from .textutils import extract_checklist, extract_deadline, extract_money


def country_currency(code: str) -> str:
    c = COUNTRIES.get(code)
    return c.currency if c else "USD"


def currency_label(cur: str) -> str:
    return "FCFA" if cur in ("XOF", "XAF") else cur

# Mots-clés par secteur, en français, anglais et portugais (texte normalisé sans accents)
CATEGORIES = {
    "informatique": ["informatique", "logiciel", "ordinateur", "reseau", "serveur", "numerique", "telecom", "licence",
                     "erp", "cyber", "software", "computer", "laptop", "ict", "network", "server", "data center",
                     "informatica", "computadores"],
    "btp": ["construction", "rehabilitation", "travaux", "batiment", "route", "voirie", "genie civil", "forage",
            "assainissement", "civil works", "building", "road", "borehole", "bridge", "obras", "construcao", "estrada"],
    "fournitures_bureau": ["fourniture de bureau", "papeterie", "consommable", "mobilier", "imprime", "agenda",
                           "calendrier", "stationery", "office supplies", "furniture", "printing", "material de escritorio"],
    "sante": ["medicament", "medical", "sante", "hopital", "laboratoire", "pharmaceutique", "reactif", "health",
              "hospital", "laboratory", "pharmaceutical", "drugs", "saude", "medicamentos"],
    "energie": ["electricite", "solaire", "energie", "groupe electrogene", "eclairage", "photovoltaique", "electricity",
                "solar", "energy", "generator", "power", "transmission line", "energia"],
    "transport_vehicules": ["vehicule", "transport", "transit", "demenagement", "carburant", "pneumatique", "vehicle",
                            "motorcycle", "fuel", "tyres", "logistics", "veiculos", "combustivel"],
    "conseil_etudes": ["etude", "consultant", "audit", "assistance technique", "formation", "manifestation d'interet",
                       "consultancy", "consulting", "feasibility", "training", "expression of interest", "technical assistance",
                       "consultoria", "estudo", "formacao"],
    "nettoyage_securite": ["nettoyage", "gardiennage", "surveillance", "securite", "entretien des locaux",
                           "desinsectisation", "cleaning", "security services", "guarding", "fumigation", "limpeza", "seguranca"],
    "agriculture": ["agricole", "semence", "engrais", "elevage", "veterinaire", "irrigation", "agricultural", "seeds",
                    "fertili", "livestock", "veterinary", "agricola", "sementes"],
    "communication_evenementiel": ["communication", "impression", "publicite", "evenementiel", "panneau", "audiovisuel",
                                   "restauration", "advertising", "media", "event", "catering", "branding", "publicidade"],
    "eau_environnement": ["eau potable", "adduction", "hydraulique", "dechets", "environnement", "water supply",
                          "sanitation", "waste", "environmental", "agua", "saneamento", "residuos"],
    "education": ["manuels scolaires", "salles de classe", "ecole", "universite", "textbooks", "classrooms", "school",
                  "university", "escolas", "manuais escolares"],
}


def classify(text: str) -> list[str]:
    t = normalize(text)
    return [cat for cat, words in CATEGORIES.items() if any(w in t for w in words)]


def first_sentences(text: str, limit: int = 420) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


class RulesAnalyzer:
    name = "rules"

    async def analyze(self, tender: RawTender) -> Analysis:
        blob = f"{tender.title}\n{tender.text}"
        deadline = tender.deadline or extract_deadline(blob)
        amount, currency = tender.amount, tender.currency
        if amount is None:
            amount, found = extract_money(blob, country_currency(tender.country))
            currency = currency or found
        currency = currency or country_currency(tender.country)
        money = f"{amount:,.0f} {currency_label(currency)}".replace(",", " ") if amount else ""
        fr = [f"Objet : {tender.title.strip()}."]
        en = [f"Subject: {tender.title.strip()}."]
        if tender.buyer:
            fr.append(f"Autorité contractante : {tender.buyer}.")
            en.append(f"Procuring entity: {tender.buyer}.")
        if money:
            fr.append(f"Montant indiqué : {money}.")
            en.append(f"Stated amount: {money}.")
        if deadline:
            fr.append(f"Date limite de dépôt : {deadline:%d/%m/%Y}.")
            en.append(f"Submission deadline: {deadline:%d %B %Y}.")
        if tender.text and len(tender.text) > len(tender.title) + 40:
            extract = first_sentences(tender.text)
            fr.append(extract)
            en.append(extract)
        return Analysis(
            summary=" ".join(fr), summary_en=" ".join(en),
            checklist=extract_checklist(blob, "fr"), checklist_en=extract_checklist(blob, "en"),
            categories=classify(blob), deadline=deadline, amount=amount, currency=currency,
            buyer=tender.buyer, engine=self.name,
        )


PROMPT = """Tu aides une PME africaine à répondre à un appel d'offres public.
L'avis peut être en français, en anglais, en portugais ou en arabe.
Voici l'avis (et éventuellement un extrait du DAO) :

TITRE : {title}
PAYS : {country}  |  RÉFÉRENCE : {reference}  |  LIEN : {url}
TEXTE :
{text}

Réponds UNIQUEMENT par un objet JSON avec ces clés :
- "summary" : résumé EN FRANÇAIS, 3 à 5 phrases claires (objet, acheteur, lots, lieu, conditions clés)
- "summary_en" : le même résumé EN ANGLAIS
- "checklist" : liste EN FRANÇAIS des pièces administratives, techniques et financières à fournir, une par
   élément, formulées comme des actions (ex. "Caution de soumission de 2 000 000 FCFA valable 120 jours")
- "checklist_en" : la même liste EN ANGLAIS
- "categories" : sous-ensemble de {categories}
- "deadline" : date limite de dépôt au format JJ/MM/AAAA, ou ""
- "amount" : montant estimé du marché (nombre), ou null
- "currency" : code ISO de la monnaie de ce montant (XOF, XAF, NGN, KES, ZAR, USD, EUR...), ou ""
- "buyer" : autorité contractante
N'invente rien : si une information n'est pas dans le texte, laisse le champ vide."""


def _parse_json(content: str) -> dict:
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise ValueError("réponse sans JSON")
    return json.loads(m.group(0))


def _to_analysis(data: dict, tender: RawTender, engine: str, fallback: Analysis) -> Analysis:
    def items(key):
        return [str(x).strip() for x in data.get(key) or [] if str(x).strip()]

    cats = [c for c in data.get("categories") or [] if c in CATEGORIES]
    amount = data.get("amount") or data.get("amount_fcfa")
    return Analysis(
        summary=str(data.get("summary") or fallback.summary).strip(),
        summary_en=str(data.get("summary_en") or fallback.summary_en).strip(),
        checklist=items("checklist") or fallback.checklist,
        checklist_en=items("checklist_en") or fallback.checklist_en,
        categories=cats or fallback.categories,
        deadline=extract_deadline(f"date limite {data.get('deadline', '')}") or fallback.deadline,
        amount=float(amount) if amount else fallback.amount,
        currency=str(data.get("currency") or "").upper()[:3] if amount else fallback.currency,
        buyer=str(data.get("buyer") or fallback.buyer),
        engine=engine,
    )


def _prompt(tender: RawTender) -> str:
    return PROMPT.format(
        title=tender.title, country=tender.country, reference=tender.reference or "-",
        url=tender.url or "-", text=tender.text[:12000] or "(non disponible)", categories=list(CATEGORIES),
    )


class LLMAnalyzer:
    name = "llm"

    def __init__(self):
        self.s = get_settings()
        self.rules = RulesAnalyzer()

    async def analyze(self, tender: RawTender) -> Analysis:
        fallback = await self.rules.analyze(tender)
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{self.s.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.s.llm_api_key}"},
                json={
                    "model": self.s.llm_model,
                    "messages": [{"role": "user", "content": _prompt(tender)}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        return _to_analysis(_parse_json(content), tender, self.name, fallback)


class DeerFlowAnalyzer:
    """Délègue l'analyse à DeerFlow via `POST /api/runs/wait` (Gateway DeerFlow 2.x, jeton PAT)."""

    name = "deerflow"

    def __init__(self):
        self.s = get_settings()
        self.rules = RulesAnalyzer()

    async def analyze(self, tender: RawTender) -> Analysis:
        fallback = await self.rules.analyze(tender)
        prompt = _prompt(tender) + (
            "\n\nSi le lien pointe vers un DAO en PDF ou une page détaillée, consulte-le pour compléter"
            " la check-list (caution, pièces administratives, critères de qualification)."
        )
        configurable = {"thinking_enabled": False, "is_plan_mode": False}
        if self.s.deerflow_model:
            configurable["model_name"] = self.s.deerflow_model
        async with httpx.AsyncClient(timeout=600) as client:
            r = await client.post(
                f"{self.s.deerflow_url.rstrip('/')}/api/runs/wait",
                headers={"Authorization": f"Bearer {self.s.deerflow_token}"},
                json={
                    "input": {"messages": [{"role": "user", "content": prompt}]},
                    "config": {"recursion_limit": 60, "configurable": configurable},
                },
            )
            r.raise_for_status()
            content = last_ai_message(r.json())
        return _to_analysis(_parse_json(content), tender, self.name, fallback)


def last_ai_message(state: dict) -> str:
    """Récupère le dernier message de l'IA dans l'état LangGraph renvoyé par DeerFlow."""
    messages = state.get("messages") or state.get("values", {}).get("messages") or []
    for msg in reversed(messages):
        if msg.get("type") in ("ai", "AIMessage") or msg.get("role") == "assistant":
            content = msg.get("content")
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            if content:
                return content
    raise ValueError("aucune réponse IA dans la sortie DeerFlow")


def _configured(value: str) -> bool:
    """Une valeur d'exemple (« dfp_... ») ne compte pas comme une clé."""
    return bool(value) and not value.strip().endswith("...")


def resolve_mode(mode: str | None = None) -> str:
    """« auto » : l'agent DeerFlow s'il est configuré, sinon un modèle d'IA s'il y a une clé, sinon les règles."""
    s = get_settings()
    mode = mode or s.analyzer_mode
    deerflow, llm = _configured(s.deerflow_token), _configured(s.llm_api_key)
    if mode == "auto":
        return "deerflow" if deerflow else "llm" if llm else "rules"
    if mode == "deerflow" and not deerflow or mode == "llm" and not llm:
        return "rules"  # moteur demandé mais non configuré : on ne bloque pas la veille
    return mode if mode in ("deerflow", "llm") else "rules"


def get_analyzer(mode: str | None = None):
    return {"deerflow": DeerFlowAnalyzer, "llm": LLMAnalyzer}.get(resolve_mode(mode), RulesAnalyzer)()
