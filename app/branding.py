"""Marque blanche : configuration validée, résolution par domaine, thème, ressources graphiques, domaines.

Une marque = une instance de la plateforme aux couleurs d'un partenaire, sur son propre domaine, avec ses
contenus, ses mentions légales, ses fonctionnalités, ses tarifs, ses e-mails et, si besoin, son propre compte
de paiement. Toutes les marques partagent la veille (les appels d'offres sont collectés une seule fois) ;
les entreprises clientes, elles, sont rattachées à une marque et cloisonnées.
"""
from __future__ import annotations

import hashlib
import io
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Brand, BrandAsset, BrandDomain

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
DOMAIN = re.compile(r"^(?=.{4,253}$)(?!-)([a-z0-9-]{1,63}(?<!-)\.)+[a-z]{2,63}$")
SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")

FONTS = {
    "public-sans": ("Public Sans", "Polices de service public : neutre, très lisible (par défaut)"),
    "ibm-plex-sans": ("IBM Plex Sans", "Corporate, technique"),
    "manrope": ("Manrope", "Moderne, géométrique"),
    "source-serif-4": ("Source Serif 4", "Éditorial, institutionnel"),
    "atkinson-hyperlegible": ("Atkinson Hyperlegible", "Lisibilité maximale (malvoyance)"),
}


class Txt(BaseModel):
    """Texte bilingue. Une valeur vide retombe sur le texte par défaut de la plateforme."""

    model_config = ConfigDict(extra="ignore")
    fr: str = ""
    en: str = ""

    def get(self, lang: str) -> str:
        return (self.en if lang == "en" else self.fr) or self.fr or self.en


def _txt(fr: str = "", en: str = "") -> Txt:
    return Txt(fr=fr, en=en)


class Theme(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ink: str = "#14213D"  # texte et en-têtes
    paper: str = "#F6F7F9"  # fond de page
    surface: str = "#FFFFFF"  # fond des documents et formulaires
    primary: str = "#0F6E5C"  # boutons, liens, actions
    accent: str = "#B07F12"  # or : cachet, logo, distinctions (contraste ≥ 3:1 sur blanc)
    danger: str = "#B42318"  # dates limites proches, erreurs
    font: Literal["public-sans", "ibm-plex-sans", "manrope", "source-serif-4", "atkinson-hyperlegible"] = "public-sans"
    heading_font: Literal["same", "public-sans", "ibm-plex-sans", "manrope", "source-serif-4",
                          "atkinson-hyperlegible"] = "same"
    radius: int = Field(6, ge=0, le=20)  # arrondi des contrôles, en pixels
    density: Literal["comfortable", "compact"] = "comfortable"
    header_style: Literal["light", "ink", "primary"] = "light"
    logo_accent: str = Field("or", max_length=20)  # partie du nom de marque écrite en couleur accent (logo texte)
    logo_height: int = Field(32, ge=20, le=72)

    @field_validator("ink", "paper", "surface", "primary", "accent", "danger")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not HEX.match(v or ""):
            raise ValueError("couleur au format #RRGGBB attendue")
        return v.upper()


class Content(BaseModel):
    model_config = ConfigDict(extra="ignore")
    tagline: Txt = _txt("L'or des marchés publics africains", "Africa's tender opportunities, every morning")
    hero_title: Txt = _txt("Les appels d'offres d'Afrique qui vous concernent, chaque matin.",
                           "The African tenders that fit your business, every morning.")
    hero_text: Txt = _txt(
        "Nous lisons chaque jour les portails officiels des 54 pays, des communautés régionales et des bailleurs. "
        "Vous recevez seulement les avis de votre métier, avec un résumé et la liste des pièces à fournir.",
        "We read the official portals of all 54 countries, regional bodies and donors every day. You only "
        "receive the notices that match your business, with a summary and the documents to submit.")
    footer_text: Txt = _txt("Veille des marchés publics pour les entreprises africaines et leurs partenaires.",
                            "Public tender monitoring for African companies and their partners.")
    support_email: str = "support@opportora.com"
    support_phone: str = ""
    support_whatsapp: str = ""
    website: str = ""
    social_linkedin: str = ""
    social_x: str = ""
    social_facebook: str = ""

    @field_validator("website", "social_linkedin", "social_x", "social_facebook")
    @classmethod
    def _url(cls, v: str) -> str:
        if v and not v.startswith("https://"):
            raise ValueError("adresse https:// attendue")
        return v


class Legal(BaseModel):
    model_config = ConfigDict(extra="ignore")
    legal_name: str = "OPTIMIUM NEXUS LLC"
    legal_form: str = "Limited Liability Company de l'État du Delaware (États-Unis)"
    registration: str = "Dossier Delaware n° 10548558"
    address: str = "251 Little Falls Drive, Wilmington, DE 19808, États-Unis"
    director: str = "Esdras Dayiri"
    hosting: str = ""
    governing_law: str = "le droit de l'État du Delaware"
    extra_terms: Txt = _txt()  # clauses propres au partenaire, ajoutées aux CGU


class Features(BaseModel):
    model_config = ConfigDict(extra="ignore")
    signup_open: bool = True
    show_pricing: bool = True
    partners: bool = True
    partner_scope: Literal["network", "brand"] = "network"  # annuaire partagé ou propre à la marque
    international: bool = True  # entreprises étrangères et option « Afrique + monde »
    whatsapp: bool = True
    telegram: bool = True
    mobile_app: bool = True
    powered_by: bool = True  # mention « propulsé par Opportora »
    languages: list[Literal["fr", "en"]] = ["fr", "en"]
    default_language: Literal["fr", "en"] = "fr"

    @model_validator(mode="after")
    def _langs(self):
        if not self.languages:
            self.languages = ["fr"]
        if self.default_language not in self.languages:
            self.default_language = self.languages[0]
        return self


class Coverage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    allowed_countries: list[str] = []  # vide = les 54 pays (+ monde si international)
    default_countries: list[str] = []
    default_sectors: list[str] = []


class PlanOverride(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool = True
    name: Txt = _txt()
    price_fcfa: int | None = Field(None, ge=0, le=10_000_000)
    price_usd: int | None = Field(None, ge=0, le=100_000)
    price_eur: int | None = Field(None, ge=0, le=100_000)


class Pricing(BaseModel):
    model_config = ConfigDict(extra="ignore")
    plans: dict[str, PlanOverride] = {}
    trial_days: int = Field(14, ge=0, le=90)
    trial_plan: Literal["essentiel", "pro", "entreprise"] = "pro"


class Email(BaseModel):
    model_config = ConfigDict(extra="ignore")
    from_name: str = ""  # vide = nom de la marque
    from_address: str = ""  # vide = adresse de la plateforme (le domaine doit être autorisé chez le prestataire SMTP)
    reply_to: str = ""
    footer: Txt = _txt()


class Payments(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mode: Literal["platform", "own_stripe"] = "platform"
    commission_pct: float = Field(0.0, ge=0, le=100)  # part de la plateforme sur les encaissements de la marque
    stripe_secret_enc: str = ""  # chiffré (Fernet), jamais réaffiché
    stripe_webhook_secret_enc: str = ""


class Mobile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    app_name: str = ""
    ios_url: str = ""
    android_url: str = ""

    @field_validator("ios_url", "android_url")
    @classmethod
    def _store_url(cls, v: str) -> str:
        if v and not re.fullmatch(r"https://[^\s<>\"']+", v):
            raise ValueError("adresse https:// attendue")
        return v


class Seo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Txt = _txt()
    description: Txt = _txt()
    noindex: bool = False


class BrandConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    theme: Theme = Theme()
    content: Content = Content()
    legal: Legal = Legal()
    features: Features = Features()
    coverage: Coverage = Coverage()
    pricing: Pricing = Pricing()
    email: Email = Email()
    payments: Payments = Payments()
    mobile: Mobile = Mobile()
    seo: Seo = Seo()


# ----------------------------------------------------------------------------------- couleurs ---
def _lum(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def ch(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


def readable_on(bg: str) -> str:
    """Blanc ou encre selon ce qui contraste le mieux avec la couleur de fond."""
    return "#FFFFFF" if contrast(bg, "#FFFFFF") >= contrast(bg, "#14213D") else "#14213D"


def mix(a: str, b: str, share_a: float) -> str:
    """Équivalent de color-mix(in srgb, a share_a, b) du CSS : sert à contrôler les couleurs dérivées."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * share_a + y * (1 - share_a)):02X}" for x, y in zip(ca, cb, strict=True))


def theme_warnings(t: Theme) -> list[str]:
    """Contrôles d'accessibilité (WCAG 2.2) affichés dans la console avant publication, y compris pour les
    couleurs que la feuille de style dérive du thème (texte secondaire, bordure des champs)."""
    out = []
    for label, fg, bg, need in (
        ("Texte sur le fond de page", t.ink, t.paper, 7.0),
        ("Texte secondaire (aides, dates) sur le fond de page", mix(t.ink, t.surface, 0.66), t.paper, 4.5),
        ("Liens et actions sur le fond de page", t.primary, t.paper, 4.5),
        ("Bordure des champs de saisie sur le fond de page", mix(t.ink, t.surface, 0.55), t.paper, 3.0),
        ("Texte sur les documents", t.ink, t.surface, 7.0),
        ("Liens et actions sur les documents", t.primary, t.surface, 4.5),
        ("Texte des boutons", readable_on(t.primary), t.primary, 4.5),
        ("Alertes de date limite", t.danger, t.surface, 4.5),
        ("Couleur accent sur les documents (logo, cachet)", t.accent, t.surface, 3.0),
    ):
        ratio = contrast(fg, bg)
        if ratio < need:
            out.append(f"{label} : contraste {ratio}:1, {need}:1 recommandé")
    return out


# ------------------------------------------------------------------------------- vue de marque ---
@dataclass
class BrandView:
    """Marque prête à l'emploi dans les gabarits, e-mails et API."""

    brand: Brand
    cfg: BrandConfig
    assets: set[str] = field(default_factory=set)
    verified_domains: list[str] = field(default_factory=list)

    @property
    def id(self) -> int:
        return self.brand.id

    @property
    def slug(self) -> str:
        return self.brand.slug

    @property
    def name(self) -> str:
        return self.brand.name

    @property
    def is_default(self) -> bool:
        return self.brand.is_default

    @cached_property
    def logo_parts(self) -> tuple[str, str, str]:
        accent = self.cfg.theme.logo_accent
        i = self.name.lower().find(accent.lower()) if accent else -1
        if i < 0:
            return self.name, "", ""
        return self.name[:i], self.name[i:i + len(accent)], self.name[i + len(accent):]

    def text(self, section: str, field: str, lang: str) -> str:
        return getattr(getattr(self.cfg, section), field).get(lang)

    @property
    def css_url(self) -> str:
        return f"/theme/{self.slug}.css?v={self.brand.version}"

    def asset_url(self, kind: str) -> str:
        return f"/marque/{self.slug}/{kind}?v={self.brand.version}"

    @property
    def base_url(self) -> str:
        if self.is_default or not self.verified_domains:
            return get_settings().base_url
        return f"https://{self.verified_domains[0]}"

    def lang_ok(self, lang: str) -> str:
        return lang if lang in self.cfg.features.languages else self.cfg.features.default_language

    def allows_country(self, code: str) -> bool:
        allowed = self.cfg.coverage.allowed_countries
        return not allowed or code in allowed

    def public_dict(self, lang: str = "fr") -> dict:
        """Ce qu'exposent l'API publique /api/brand et le manifeste (aucun secret)."""
        t = self.cfg.theme
        return {
            "slug": self.slug, "name": self.name, "tagline": self.cfg.content.tagline.get(lang),
            "colors": {k: getattr(t, k) for k in ("ink", "paper", "surface", "primary", "accent", "danger")}
            | {"on_primary": readable_on(t.primary)},
            "font": t.font, "radius": t.radius, "logo_accent": t.logo_accent,
            "logo_url": self.asset_url("logo") if "logo" in self.assets else None,
            "support_email": self.cfg.content.support_email,
            "features": self.cfg.features.model_dump(include={"partners", "international", "mobile_app", "languages",
                                                              "default_language", "show_pricing"}),
            "base_url": self.base_url, "powered_by": self.cfg.features.powered_by and not self.is_default,
        }


def load_config(brand: Brand) -> BrandConfig:
    try:
        return BrandConfig.model_validate(brand.config or {})
    except Exception:  # noqa: BLE001 - une configuration corrompue ne doit jamais casser le site
        return BrandConfig()


def view(brand: Brand, db: Session | None = None) -> BrandView:
    """Vue autonome : images et domaines chargés tout de suite (utilisable après fermeture de la session)."""
    from sqlalchemy.orm import object_session

    sess = db or object_session(brand)
    assets = set(sess.scalars(select(BrandAsset.kind).where(BrandAsset.brand_id == brand.id))) if sess else set()
    domains = [d.domain for d in brand.domains if d.verified_at] if sess else []
    return BrandView(brand, load_config(brand), assets, domains)


# ------------------------------------------------------------------------------- résolution ---
def ensure_default_brand(db: Session) -> Brand:
    brand = db.scalar(select(Brand).where(Brand.is_default.is_(True)))
    if brand is None:
        brand = Brand(slug="opportora", name=get_settings().app_name, is_default=True,
                      config=BrandConfig().model_dump())
        db.add(brand)
        db.commit()
    return brand


def normalize_host(host: str) -> str:
    host = (host or "").split(":")[0].strip().lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def resolve(db: Session, host: str) -> Brand:
    """Marque servie pour un nom de domaine. Domaine inconnu ou non vérifié : marque par défaut."""
    h = normalize_host(host)
    if h:
        dom = db.scalar(select(BrandDomain).where(BrandDomain.domain == h, BrandDomain.verified_at.is_not(None)))
        if dom and dom.brand.status == "active":
            return dom.brand
    return ensure_default_brand(db)


def brand_for_company(db: Session, company) -> BrandView:
    brand = db.get(Brand, company.brand_id) if company and company.brand_id else None
    return view(brand or ensure_default_brand(db), db)


def bump(brand: Brand) -> None:
    brand.version = (brand.version or 1) + 1
    brand.updated_at = datetime.now(UTC)


# ---------------------------------------------------------------------------------- domaines ---
def new_domain(brand: Brand, domain: str) -> BrandDomain:
    domain = normalize_host(domain)
    if not DOMAIN.match(domain):
        raise ValueError("Nom de domaine invalide")
    platform = normalize_host(get_settings().base_url.split("//", 1)[-1])
    if domain == platform or domain.endswith("." + platform):
        raise ValueError("Ce domaine appartient à la plateforme")
    return BrandDomain(brand=brand, domain=domain, token=secrets.token_hex(16))


def txt_record_name(domain: str) -> str:
    return f"_opportora.{domain}"


def txt_record_value(d: BrandDomain) -> str:
    return f"opportora-verify={d.token}"


def check_domain(d: BrandDomain, resolver=None) -> bool:
    """Vérifie l'enregistrement TXT _opportora.<domaine> = opportora-verify=<jeton>."""
    import dns.resolver

    d.last_check_at = datetime.now(UTC)
    try:
        answers = (resolver or dns.resolver.Resolver()).resolve(txt_record_name(d.domain), "TXT", lifetime=8)
        values = {b"".join(r.strings).decode(errors="ignore") for r in answers}
    except Exception as exc:  # noqa: BLE001
        d.last_error = f"Enregistrement TXT introuvable ({type(exc).__name__})"
        return False
    if txt_record_value(d) in values:
        d.verified_at, d.last_error = d.verified_at or datetime.now(UTC), ""
        return True
    d.last_error = "Enregistrement TXT présent mais valeur différente"
    return False


# ---------------------------------------------------------------------------- images de marque ---
ASSET_RULES = {  # type : (largeur max, hauteur max, format de sortie)
    "logo": (640, 200, "PNG"),
    "logo_dark": (640, 200, "PNG"),
    "favicon": (256, 256, "PNG"),
    "og": (1200, 630, "JPEG"),
}
MAX_UPLOAD = 2 * 1024 * 1024


def process_image(kind: str, raw: bytes) -> tuple[bytes, str, int, int]:
    """Valide et ré-encode l'image : seuls les pixels sont conservés (métadonnées, scripts et
    contenus cachés éliminés). Formats acceptés : PNG, JPEG, WebP. SVG refusé (risque de script)."""
    from PIL import Image, ImageOps

    if kind not in ASSET_RULES:
        raise ValueError("Type d'image inconnu")
    if not raw or len(raw) > MAX_UPLOAD:
        raise ValueError("Image vide ou trop lourde (2 Mo maximum)")
    Image.MAX_IMAGE_PIXELS = 25_000_000
    try:
        img = Image.open(io.BytesIO(raw))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise ValueError("Format accepté : PNG, JPEG ou WebP")
        img.load()
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Fichier image illisible") from exc
    img = ImageOps.exif_transpose(img)
    max_w, max_h, fmt = ASSET_RULES[kind]
    img.thumbnail((max_w, max_h))
    if kind == "favicon":
        side = max(img.size)
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
        img = canvas
    out = io.BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(out, "JPEG", quality=86, optimize=True)
        mime = "image/jpeg"
    else:
        img.convert("RGBA").save(out, "PNG")
        mime = "image/png"
    return out.getvalue(), mime, img.width, img.height


def save_asset(db: Session, brand: Brand, kind: str, raw: bytes) -> BrandAsset:
    data, mime, w, h = process_image(kind, raw)
    asset = db.scalar(select(BrandAsset).where(BrandAsset.brand_id == brand.id, BrandAsset.kind == kind))
    if asset is None:
        asset = BrandAsset(brand_id=brand.id, kind=kind)
        db.add(asset)
    asset.data, asset.mime, asset.width, asset.height = data, mime, w, h
    asset.sha = hashlib.sha256(data).hexdigest()
    bump(brand)
    db.commit()
    return asset


# ---------------------------------------------------------------------------------- thème CSS ---
def _font_faces() -> str:
    files = {
        "public-sans": [("public-sans-latin-wght-normal", "100 900"), ("public-sans-latin-ext-wght-normal", "100 900")],
        "ibm-plex-sans": [("ibm-plex-sans-latin-wght-normal", "100 700"), ("ibm-plex-sans-latin-ext-wght-normal", "100 700")],
        "manrope": [("manrope-latin-wght-normal", "200 800"), ("manrope-latin-ext-wght-normal", "200 800")],
        "source-serif-4": [("source-serif-4-latin-wght-normal", "200 900"), ("source-serif-4-latin-ext-wght-normal", "200 900")],
        "atkinson-hyperlegible": [("atkinson-hyperlegible-latin-400-normal", "400"), ("atkinson-hyperlegible-latin-ext-400-normal", "400"),
                                  ("atkinson-hyperlegible-latin-700-normal", "700"), ("atkinson-hyperlegible-latin-ext-700-normal", "700")],
    }
    latin_ext = ("U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,"
                 "U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF")
    latin = ("U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,"
             "U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD")
    css = []
    for key, entries in files.items():
        family = FONTS[key][0]
        for fname, weight in entries:
            rng = latin_ext if "latin-ext" in fname else latin
            css.append(f"@font-face{{font-family:'{family}';font-style:normal;font-display:swap;font-weight:{weight};"
                       f"src:url(/static/fonts/{fname}.woff2) format('woff2');unicode-range:{rng}}}")
    return "\n".join(css)


FONT_FACES = _font_faces()


def theme_css(bv: BrandView) -> str:
    t = bv.cfg.theme
    family = FONTS[t.font][0]
    heading = family if t.heading_font == "same" else FONTS[t.heading_font][0]
    stack = "system-ui,-apple-system,'Segoe UI',Roboto,sans-serif"
    serif = t.font == "source-serif-4"
    header_bg = {"light": t.surface, "ink": t.ink, "primary": t.primary}[t.header_style]
    space = 1.0 if t.density == "comfortable" else 0.8
    return f"""{FONT_FACES}
:root{{
--ink:{t.ink};--paper:{t.paper};--surface:{t.surface};--primary:{t.primary};--accent:{t.accent};--danger:{t.danger};
--on-primary:{readable_on(t.primary)};--header-bg:{header_bg};--header-fg:{readable_on(header_bg)};
--radius:{t.radius}px;--radius-doc:{max(0, t.radius - 3)}px;--space:{space};--logo-h:{t.logo_height}px;
--font:'{family}',{stack};--font-heading:'{heading}',{stack};--body-leading:{1.65 if serif else 1.55};
}}"""
