"""Parcours réels dans le navigateur : client, préparation de l'offre, administration, marque blanche, téléphone."""
import re

import pytest
from conftest import BASE, demo

CLIENT_PAGES = ["/app", "/app/coffre", "/app/prevus", "/app/attributions", "/app/cautions", "/app/groupements",
                "/app/partenaires", "/app/profil", "/app/abonnement", "/app/securite"]
PUBLIC_PAGES = ["/", "/inscription", "/connexion", "/mot-de-passe-oublie", "/cgu", "/confidentialite", "/mentions-legales"]

# Contrôles d'accessibilité de base, exécutés dans la page
A11Y = """() => {
  const problems = [];
  if (!document.documentElement.lang) problems.push('lang absent');
  if (document.querySelectorAll('h1').length !== 1) problems.push('h1 : ' + document.querySelectorAll('h1').length);
  document.querySelectorAll('img').forEach(i => { if (!i.hasAttribute('alt')) problems.push('img sans alt : ' + i.src); });
  document.querySelectorAll('input, select, textarea').forEach(el => {
    if (['hidden', 'submit', 'button'].includes(el.type)) return;
    const labelled = el.labels && el.labels.length || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')
      || el.closest('label');
    if (!labelled) problems.push('champ sans libellé : ' + (el.name || el.id || el.type));
  });
  let last = 0;
  document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach(h => {
    const level = +h.tagName[1];
    if (last && level > last + 1) problems.push('titre h' + last + ' suivi de h' + level + ' : ' + h.textContent.trim().slice(0, 40));
    last = level;
  });
  document.querySelectorAll('a, button').forEach(el => {
    if (!(el.textContent.trim() || el.getAttribute('aria-label') || el.querySelector('img[alt]:not([alt=""])')))
      problems.push('lien ou bouton sans texte : ' + el.outerHTML.slice(0, 80));
  });
  return problems;
}"""

OVERFLOW = """() => {
  const W = document.documentElement.clientWidth;
  const inScroll = e => { for (let p = e.parentElement; p; p = p.parentElement) {
    const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') return true; } return false; };
  const bad = [];
  for (const e of document.querySelectorAll('body *')) {
    const r = e.getBoundingClientRect();
    if (r.width && r.right > W + 1 && !inScroll(e) && e.parentElement.getBoundingClientRect().right <= W + 1)
      bad.push(e.tagName.toLowerCase() + '.' + e.className);
  }
  return bad.slice(0, 5);
}"""


def visit(page, path):
    r = page.goto(path if path.startswith("http") else BASE + path, wait_until="networkidle")
    assert r and r.status < 400, f"{path} : {r.status if r else 'aucune réponse'}"
    return r


# --- Client --------------------------------------------------------------------------------------------
def test_dashboard_lists_selected_tenders(client_page):
    visit(client_page, "/app")
    assert client_page.locator("h1").inner_text() == "Mes appels d'offres"
    assert client_page.get_by_text("Acquisition de serveurs, ordinateurs et équipements réseau").count() >= 1


def test_tender_decision_and_checklist_without_reload(client_page, ids):
    visit(client_page, f"/app/ao/{ids['tender']}")
    assert "Vous pouvez y aller" in client_page.locator("#decision").inner_text()
    label = client_page.locator("[data-progress-label]")
    before = label.inner_text()
    box = client_page.locator("[data-checklist] button[aria-checked=false]").first
    url = client_page.url
    box.click()
    client_page.wait_for_function("b => b.getAttribute('aria-checked') === 'true'", arg=box.element_handle())
    assert client_page.url == url  # coché en arrière-plan, sans rechargement
    assert label.inner_text() != before
    assert client_page.errors == []


def test_vault_upload_and_download(client_page, tmp_path):
    visit(client_page, "/app/coffre")
    pdf = tmp_path / "assurance.pdf"
    pdf.write_bytes(demo._pdf("Attestation d'assurance"))
    client_page.select_option("select[name=kind]", "assurance")
    client_page.set_input_files("input[type=file][name=file]", str(pdf))
    with client_page.expect_navigation():
        client_page.locator("form[enctype='multipart/form-data'] button").first.click()
    assert "ok=1" in client_page.url
    row = client_page.locator("tr", has_text="Attestation d'assurance")
    with client_page.expect_download() as dl:
        row.get_by_text("Télécharger").click()
    assert dl.value.suggested_filename.endswith(".pdf")


def test_consortium_message_is_posted(client_page, ids):
    visit(client_page, f"/app/groupements/{ids['consortium']}")
    client_page.fill("textarea[name=text]", "Planning validé avec Solaria, dépôt le 05/01.")
    with client_page.expect_navigation():
        client_page.locator("#echanges form button").click()
    assert client_page.get_by_text("Planning validé avec Solaria").count() == 1


def test_word_document_download(client_page, ids):
    visit(client_page, f"/app/ao/{ids['tender']}/redaction/lettre_soumission")
    with client_page.expect_download() as dl:
        client_page.get_by_text("Télécharger (Word)").click()
    assert dl.value.suggested_filename.endswith(".docx")


@pytest.mark.parametrize("path", CLIENT_PAGES + ["/app/ao/{tender}", "/app/ao/{tender}/redaction/lettre_soumission",
                                                 "/app/groupements/{consortium}"])
def test_client_pages_have_no_js_error_and_basic_accessibility(client_page, ids, path):
    visit(client_page, path.format(**ids))
    assert client_page.evaluate(A11Y) == []
    assert client_page.errors == []


def test_logout_closes_the_session(fresh_client_page):
    page = fresh_client_page
    visit(page, "/app")
    cookies = page.context.cookies()
    with page.expect_navigation():
        page.locator("form[action='/deconnexion'] button").first.click()
    page.context.add_cookies(cookies)  # cookie copié avant la déconnexion
    visit(page, "/app")
    assert "/connexion" in page.url


# --- Public et marque blanche -------------------------------------------------------------------------
@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_pages(anonymous_page, path):
    r = visit(anonymous_page, path)
    assert "default-src 'self'" in r.headers.get("content-security-policy", "")
    assert anonymous_page.evaluate(A11Y) == []
    assert anonymous_page.errors == []


def test_private_pages_redirect_to_login(anonymous_page):
    visit(anonymous_page, "/app/coffre")
    assert "/connexion" in anonymous_page.url
    r = anonymous_page.goto(f"{BASE}/admin")
    assert "/connexion" in anonymous_page.url or r.status == 404


def test_white_label_site_is_served_on_its_domain(anonymous_page):
    visit(anonymous_page, f"http://sahel.localhost:{demo.PORT}/")
    assert "Les marchés publics du Sahel" in anonymous_page.locator("h1").inner_text()
    assert "/theme/sahel.css" in anonymous_page.content()


# --- Administration -------------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/admin", "/admin/sources", "/admin/entreprises", "/admin/marques",
                                  "/admin/plans", "/admin/attributions", "/admin/cautions", "/admin/audit"])
def test_admin_pages(admin_page, path):
    visit(admin_page, path)
    assert admin_page.evaluate(A11Y) == []
    assert admin_page.errors == []


@pytest.mark.parametrize("tab", ["identite", "theme", "contenus", "domaines", "fonctions", "couverture", "tarifs", "emails",
                                 "legal", "paiements", "mobile", "seo", "equipe", "avance"])
def test_brand_console_tabs_accessibility(admin_page, tab):
    visit(admin_page, f"/admin/marques/sahel?tab={tab}")
    assert admin_page.evaluate(A11Y) == []
    assert admin_page.errors == []


def test_brand_theme_live_preview(admin_page):
    visit(admin_page, "/admin/marques/sahel?tab=theme")
    preview = admin_page.locator("[data-preview]")
    admin_page.fill("input[name=primary]", "#0B5D1E")
    admin_page.locator("input[name=primary]").dispatch_event("input")
    assert preview.evaluate("e => e.style.getPropertyValue('--pv-primary')").upper() == "#0B5D1E"
    assert admin_page.errors == []


def test_client_cannot_open_admin(client_page):
    r = client_page.goto(f"{BASE}/admin")
    assert r.status == 404


# --- Téléphone -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path", CLIENT_PAGES + ["/app/ao/{tender}", "/app/groupements/{consortium}",
                                                 "/app/ao/{tender}/redaction/lettre_soumission"])
def test_phone_pages_fit_the_screen(phone_page, ids, path):
    visit(phone_page, path.format(**ids))
    assert phone_page.evaluate(OVERFLOW) == [], "contenu plus large que l'écran"
    assert phone_page.evaluate("document.documentElement.scrollWidth") <= 390


def test_csrf_token_is_required_from_the_browser(client_page):
    visit(client_page, "/app/profil")
    status = client_page.evaluate("""async () => (await fetch('/app/profil', {method: 'POST', credentials: 'same-origin',
        body: new URLSearchParams({sectors: 'btp'})})).status""")
    assert status == 403


def test_no_secret_in_page_source(admin_page):
    visit(admin_page, "/admin/marques/sahel?tab=paiements")
    assert not re.search(r"sk_(live|test)_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9]{10,}", admin_page.content())
