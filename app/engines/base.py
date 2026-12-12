"""Contrats communs aux moteurs de collecte (Browser-Use / HTTP) et d'analyse (DeerFlow / LLM / règles)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

import yaml

from ..config import BASE_DIR


@dataclass
class Source:
    id: str
    name: str
    country: str  # "XX" = source multi-pays (le pays est lu sur chaque avis)
    url: str
    engine: str = "http"
    verified: bool = False
    enabled: bool = True
    zone: str = ""
    selectors: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.zone:
            from ..countries import zone_of

            self.zone = "INTERNATIONAL" if self.country == "XX" else zone_of(self.country)


@dataclass
class RawTender:
    """Avis tel que lu sur le portail, avant analyse."""

    source_id: str
    country: str
    zone: str
    title: str
    url: str = ""
    reference: str = ""
    buyer: str = ""
    published_at: datetime | None = None
    deadline: datetime | None = None
    amount: float | None = None
    currency: str = ""
    text: str = ""

    @property
    def fingerprint(self) -> str:
        key = f"{self.source_id}|{normalize(self.reference or self.title)}|{self.url}"
        return hashlib.sha256(key.encode()).hexdigest()


@dataclass
class Analysis:
    summary: str
    checklist: list[str]
    categories: list[str]
    summary_en: str = ""
    checklist_en: list[str] = field(default_factory=list)
    currency: str = ""
    deadline: datetime | None = None
    amount: float | None = None
    buyer: str = ""
    engine: str = ""


class Collector(Protocol):
    name: str

    async def collect(self, source: Source) -> list[RawTender]: ...


class Analyzer(Protocol):
    name: str

    async def analyze(self, tender: RawTender) -> Analysis: ...


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text).strip()


def load_sources(path: Path | None = None, include_disabled: bool = False) -> list[Source]:
    data = yaml.safe_load((path or BASE_DIR / "sources.yaml").read_text(encoding="utf-8"))
    sources = [Source(**s) for s in data["sources"]]
    return [s for s in sources if include_disabled or (s.enabled and s.url)]
