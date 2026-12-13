"""Contrat entre l'API et l'application mobile : chaque champ déclaré dans les types TypeScript de mobile/
existe dans la réponse réelle de l'API, avec un type compatible. Un renommage côté serveur casse ce test
avant de casser l'application installée sur les téléphones."""
import asyncio
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.engines.base import RawTender
from app.main import app
from app.pipeline import match_and_deliver, store_and_analyze

MOBILE = Path(__file__).resolve().parents[1] / "mobile" / "src" / "lib"
PW = "Garba-Alloco-2027!"
TS_TO_PY = {"string": (str,), "number": (int, float), "boolean": (bool,), "null": (type(None),)}


def ts_type(source: str, name: str) -> dict[str, tuple[bool, str]]:
    """Champs de premier niveau d'un `type Nom = { ... }` : {champ: (optionnel, type)}."""
    start = re.search(rf"type {name} = {{", source)
    assert start, f"type {name} introuvable"
    i, depth, body = start.end(), 1, []
    while depth:
        ch = source[i]
        depth += ch == "{"
        depth -= ch == "}"
        if depth:
            body.append(ch)
        i += 1
    text, fields, level, current = "".join(body), {}, 0, ""
    for ch in text + ";":  # découpe sur ; et retours à la ligne, hors des accolades imbriquées
        level += ch == "{"
        level -= ch == "}"
        if ch in ";\n" and level == 0:
            m = re.match(r"\s*(\w+)(\?)?:\s*(.+?)\s*,?\s*$", current, re.S)
            if m:
                fields[m.group(1)] = (bool(m.group(2)), " ".join(m.group(3).split()))
            current = ""
        else:
            current += ch
    return fields


def compatible(ts: str, value) -> bool:
    if ts.startswith("{"):
        return isinstance(value, dict) or value is None and "null" in ts
    if ts.endswith("[]"):
        return isinstance(value, list)
    if ts.startswith("NonNullable") or "'" in ts:  # union de littéraux : vérifiée à part
        return isinstance(value, str)
    allowed = tuple(t for part in ts.split("|") for t in TS_TO_PY.get(part.strip(), (object,)))
    return isinstance(value, allowed) and not (isinstance(value, bool) and bool not in allowed)


def check(name: str, source: str, payload: dict) -> None:
    for field, (optional, ts) in ts_type(source, name).items():
        if field not in payload:
            assert optional, f"{name}.{field} attendu par l'application, absent de l'API"
            continue
        assert compatible(ts, payload[field]), f"{name}.{field} : {ts} attendu, reçu {payload[field]!r}"


def test_api_matches_the_mobile_types():
    api_ts = (MOBILE / "api.ts").read_text(encoding="utf-8")
    theme_ts = (MOBILE / "theme.tsx").read_text(encoding="utf-8")
    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json={"company_name": "Contrat Mobile", "country": "CI", "email": "contrat@mobile.ci",
                                              "password": PW, "accept_terms": True, "sectors": ["informatique"],
                                              "keywords": ["serveur"]})
        assert r.status_code == 200, r.text
        with SessionLocal() as db:
            tenders = asyncio.run(store_and_analyze(db, [RawTender(
                "contrat", "CI", "UEMOA", "Acquisition de serveurs informatiques pour le contrat mobile",
                url="https://exemple.ci/ao/contrat", deadline=datetime.now(UTC) + timedelta(days=12), amount=12_000_000,
                text="Serveur, réseau. Caution de soumission. RCCM, attestation fiscale.")]))
            match_and_deliver(db, tenders, send=False)
        token = c.post("/api/auth/token", json={"email": "contrat@mobile.ci", "password": PW}).json()["access_token"]
        h = {"authorization": f"Bearer {token}"}

        matches = c.get("/api/matches", headers=h).json()
        assert matches, "aucun appel d'offres pour vérifier le contrat"
        check("Tender", api_ts, matches[0])
        check("Tender", api_ts, c.get(f"/api/tenders/{matches[0]['id']}", headers=h).json())
        statuses = re.findall(r"'(\w+)'", re.search(r"status\?: ([^;]+);", api_ts).group(1))
        assert matches[0]["status"] in statuses

        me = c.get("/api/me", headers=h).json()
        check("Me", api_ts, me)
        me_fields = ts_type(api_ts, "Me")
        for part in ("user", "company"):
            for field in re.findall(r"(\w+):", me_fields[part][1]):
                assert field in me[part], f"Me.{part}.{field} absent de l'API"

        brand = c.get("/api/brand").json()
        check("Brand", theme_ts, brand)
        for field in ts_type(theme_ts, "BrandColors"):
            assert field in brand["colors"] or ts_type(theme_ts, "BrandColors")[field][0], f"Brand.colors.{field} absent"

        # les modifications que l'application envoie sont acceptées
        mid = matches[0]["match_id"]
        assert c.patch(f"/api/matches/{mid}?status=saved", headers=h).json() == {"ok": True}
        assert c.post("/api/devices", json={"token": "ExponentPushToken[contrat]", "platform": "android"},
                      headers=h).status_code == 200
