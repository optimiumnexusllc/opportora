"""Tests de parcours dans un vrai navigateur (Playwright + Chromium).

    make e2e        # ou : pytest e2e -q

La plateforme est lancée sur un port local avec une base SQLite temporaire et les données de démonstration de
scripts/captures.py (aucun service externe). Ces tests vérifient ce que les tests unitaires ne voient pas :
JavaScript réel sous la politique de sécurité du contenu, affichage sur téléphone, accessibilité de base.
"""
import os
import pathlib
import shutil
import sys

import pytest

os.environ.setdefault("CAPTURES_PORT", "8766")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import scripts.captures as demo  # noqa: E402  (fixe la configuration avant l'import de l'application)

BASE = demo.BASE


@pytest.fixture(scope="session")
def ids():
    data = demo.seed()
    demo.serve()
    yield data
    shutil.rmtree(demo.WORK, ignore_errors=True)


@pytest.fixture(scope="session")
def browser(ids):  # les données de démonstration sont créées avant le démarrage de Playwright
    from playwright.sync_api import sync_playwright

    chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as p:
        opts = {"args": ["--lang=fr-FR"]}
        b = p.chromium.launch(executable_path=chrome, **opts) if chrome else p.chromium.launch(**opts)
        yield b
        b.close()


def _context(browser, fmt, account):
    ctx = browser.new_context(locale="fr-FR", timezone_id="Africa/Abidjan", **fmt)
    page = ctx.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    if account:
        email, pwd = (demo.DEMO_EMAIL, demo.DEMO_PASSWORD) if account == "demo" else (demo.ADMIN_EMAIL, demo.ADMIN_PASSWORD)
        page.goto(f"{BASE}/connexion")
        page.fill("#email", email)
        page.fill("#password", pwd)
        with page.expect_navigation():
            page.click("form .btn")
    page.errors = errors  # erreurs JavaScript et violations de la politique de sécurité du contenu
    return ctx, page


@pytest.fixture
def client_page(browser, ids):
    ctx, page = _context(browser, demo.DESKTOP, "demo")
    yield page
    ctx.close()


@pytest.fixture
def admin_page(browser, ids):
    ctx, page = _context(browser, demo.DESKTOP, "admin")
    yield page
    ctx.close()


@pytest.fixture
def phone_page(browser, ids):
    ctx, page = _context(browser, demo.PHONE, "demo")
    yield page
    ctx.close()


@pytest.fixture
def anonymous_page(browser, ids):
    ctx, page = _context(browser, demo.DESKTOP, None)
    yield page
    ctx.close()
