"""Configuration centrale de Opportora (variables d'environnement / fichier .env)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="OPP_", extra="ignore")

    app_name: str = "Opportora"
    brand_accent: str = "or"  # partie du nom affichée en or dans le logo
    tagline_fr: str = "L'or des marchés publics africains"
    tagline_en: str = "Africa's tender opportunities, every morning"
    company_legal_name: str = "OPTIMIUM NEXUS LLC"
    company_legal_form: str = "Limited Liability Company de l'État du Delaware (États-Unis)"
    company_registration: str = "Dossier Delaware n° 10548558"
    company_address: str = "251 Little Falls Drive, Wilmington, DE 19808, États-Unis"
    publication_director: str = "Esdras Dayiri"
    hosting_provider: str = "à compléter : nom et adresse de l'hébergeur du serveur"
    base_url: str = "http://localhost:8000"
    support_email: str = "support@opportora.com"
    secret_key: str = "change-me-en-production-avec-une-cle-de-48-caracteres-minimum"
    environment: str = "development"  # development | production
    database_url: str = "sqlite:///./opportora.db"
    timezone: str = "Africa/Abidjan"  # l'Afrique couvre UTC-1 à UTC+4 ; 06:07 GMT = matinée partout
    daily_run_hour: int = 6  # heure locale de la veille quotidienne
    admin_email: str = "admin@opportora.com"

    # --- Moteur de collecte -------------------------------------------------
    # "http"        : collecteur rapide (httpx + sélecteurs CSS) pour portails simples
    # "browser_use" : agent Browser-Use (portails JavaScript, pagination, formulaires)
    # "auto"        : http d'abord, Browser-Use si la source le demande ou si http ne trouve rien
    collector_mode: str = "auto"
    browser_use_llm: str = "openai:gpt-4.1-mini"  # chaîne de modèle Pydantic AI
    browser_use_api_key: str = ""  # clé Browser Use Cloud (optionnelle si navigateur local)
    browser_use_local: bool = True  # True = Chromium local headless

    # --- Moteur d'analyse ---------------------------------------------------
    # "deerflow" : agent DeerFlow (recherche approfondie, lecture du DAO, sous-agents)
    # "llm"      : appel direct à un LLM compatible OpenAI
    # "rules"    : extraction hors ligne par règles (aucune clé requise)
    # "auto"     : DeerFlow s'il est configuré, sinon le LLM s'il y a une clé, sinon les règles
    analyzer_mode: str = "auto"
    deerflow_url: str = "http://host.docker.internal:2026"  # nginx de DeerFlow
    deerflow_token: str = ""  # Personal Access Token DeerFlow (dfp_...)
    deerflow_model: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4.1-mini"

    # --- Notifications -------------------------------------------------------
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Opportora <alertes@opportora.com>"
    whatsapp_token: str = ""  # WhatsApp Cloud API (Meta)
    whatsapp_phone_id: str = ""
    whatsapp_verify_token: str = ""  # jeton choisi lors de l'abonnement du webhook (assistant WhatsApp)
    whatsapp_app_secret: str = ""  # secret de l'application Meta : signature X-Hub-Signature-256
    transcribe_model: str = "whisper-1"  # transcription des notes vocales (API compatible OpenAI)
    telegram_bot_token: str = ""

    # --- Paiement -------------------------------------------------------------
    cinetpay_api_key: str = ""
    cinetpay_site_id: str = ""
    cinetpay_secret_key: str = ""  # clé HMAC pour vérifier les notifications
    paystack_secret_key: str = ""
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    trial_days: int = 14

    # --- Sécurité -------------------------------------------------------------
    redis_url: str = ""  # ex. redis://:motdepasse@redis:6379/0 (limitation de débit partagée entre processus)
    session_hours: int = 12  # durée d'une session web
    access_minutes: int = 15  # durée d'un jeton d'accès mobile
    refresh_days: int = 30  # durée d'un jeton de rafraîchissement mobile
    admin_require_2fa: bool = True  # la console d'administration exige la double authentification
    password_min_length: int = 10
    login_max_failures: int = 5  # échecs avant verrouillage temporaire du compte
    login_lock_minutes: int = 15
    trusted_proxy_hops: int = 1  # Caddy devant l'application

    # --- Exploitation ---------------------------------------------------------
    sentry_dsn: str = ""
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
