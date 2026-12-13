# Modèle de menaces

Méthodes **STRIDE** (sécurité) et **LINDDUN** (vie privée), appliquées à Opportora tel qu'il est déployé : un VPS, Docker, Caddy, PostgreSQL et Redis. À relire à chaque nouvelle fonction qui touche une frontière de confiance.

## Ce qu'il faut protéger

| Actif | Pourquoi il compte |
|---|---|
| Pièces du coffre-fort (attestations fiscales et sociales, RCCM, états financiers) | Documents officiels des entreprises : fraude, usurpation |
| Dossiers d'appel d'offres et brouillons d'offres | Avantage concurrentiel : prix, méthodologie, partenaires |
| Comptes et sessions | Accès à tout ce qui précède |
| Console d'administration et marques blanches | Contrôle de toutes les entreprises, des tarifs et des paiements |
| Paiements et abonnements | Revenus de la plateforme et de ses partenaires |
| Secrets (`.env`, clés Stripe des marques, phrase des sauvegardes) | Clés de tout le reste |
| Réputation d'envoi (SMTP, WhatsApp) | Une plateforme qui envoie du spam est bloquée par les messageries |

## Frontières de confiance

```
 Internet ──► Caddy (TLS, limites de taille) ──► application (gunicorn) ──► PostgreSQL / Redis
    │                                              │        │
    │  clients, administrateurs de marque,         │        ├──► IA (DeerFlow, modèle) : avis, dossiers
    │  banques (liens de caution), Meta,           │        ├──► prestataires : Stripe, CinetPay, Paystack,
    │  Stripe, CinetPay, Paystack (webhooks)       │        │     SMTP, Meta, Telegram, Expo
    │                                              │        └──► 74 portails publics (collecte)
    └──────────────────────────────────────────────┘
                      GitHub Actions ──(SSH, clé dédiée)──► serveur
```

1. **Navigateur ou application mobile ↔ plateforme :** tout ce qui arrive est non fiable.
2. **Entreprise ↔ entreprise :** l'isolement entre clients repose sur le filtre `company_id`.
3. **Marque ↔ plateforme :** l'administrateur d'une marque est un partenaire, pas l'exploitant.
4. **Plateforme ↔ portails tiers :** le contenu collecté est une donnée, jamais une instruction.
5. **Plateforme ↔ IA :** ce que le modèle produit est une donnée non fiable.
6. **CI ↔ serveur :** seule une version validée est déployée, avec la clé SSH limitée au compte `deploy`.

## STRIDE

| Menace | Exemple concret | Mesures en place |
|---|---|---|
| **S**poofing (usurpation) | Vol de mot de passe ; e-mail au nom de la plateforme ; faux webhook de paiement | PBKDF2 à 600 000 itérations. Verrouillage temporaire après plusieurs échecs. Double authentification à usage unique, limitée par compte. TLS vérifié vers le SMTP. Expéditeur des marques limité à leurs domaines vérifiés. Webhooks signés et revérifiés |
| **T**ampering (altération) | Modifier le dossier d'une autre entreprise ; faux paiement ; dépendance piégée | Filtre `company_id` sur chaque objet. CSRF sur toutes les modifications. Paiement lié au bon compte, au bon montant et à la bonne devise. Dépendances verrouillées par empreinte. Image testée puis analysée (Trivy) avant déploiement |
| **R**epudiation (contestation) | « Je n'ai jamais téléchargé cette pièce » | Journal d'audit : connexions, téléchargements et suppressions du coffre-fort, paiements, actions d'administration, écarts de paiement |
| **I**nformation disclosure (fuite) | Lire le coffre-fort d'un concurrent ; requête forcée vers les métadonnées de l'hébergeur ; fuite d'une sauvegarde | Coffre-fort chiffré (clé dédiée). Refus des adresses internes à chaque redirection du collecteur. Sauvegardes chiffrées en AES-256. En-têtes `no-store`, CSP stricte. Console invisible (404) pour les autres comptes |
| **D**enial of service (déni de service) | Inscriptions en masse ; PDF géant pour l'OCR ; page de portail énorme | Limites de débit (Redis). Taille des envois bornée par Caddy et par l'application. Rendu OCR plafonné à 3 500 pixels de côté, 40 pages. Réponses collectées plafonnées à 15 Mo |
| **E**levation of privilege (élévation de droits) | Devenir administrateur ; un administrateur de marque qui sort de sa marque | Aucun droit par l'inscription. `brand_access` et réglages réservés à la plateforme. Nomination limitée aux utilisateurs de sa marque. Conteneur sans root. Règle sudo limitée à `/usr/local/bin/opportora` |

## LINDDUN (vie privée)

| Menace | Où | Mesures |
|---|---|---|
| **L**inkability (recoupement) | Annuaire des partenaires | Inscription volontaire, nom, pays, secteurs et présentation seulement. Coordonnées jamais publiées : c'est l'entreprise contactée qui répond |
| **I**dentifiability (identification) | Journaux d'accès, audit | Adresses IP conservées dans le journal d'audit pour la sécurité ; durée de conservation à fixer dans la politique de confidentialité |
| **N**on-repudiation (preuve non voulue) | Échanges WhatsApp | Seuls les messages utiles au service sont gardés ; pas de lecture des contacts |
| **D**etectability (révélation d'existence) | « Compte existant » à l'inscription | Message identique à la réinitialisation, que le compte existe ou non ; reste visible à l'inscription (compromis assumé) |
| **D**isclosure (divulgation) | Données envoyées à l'IA | Avis publics et dossiers d'appel d'offres, sans coordonnées personnelles. Prévoir un accord de traitement avec le fournisseur |
| **U**nawareness (méconnaissance) | Traitements | Politique de confidentialité et CGU publiées (`/confidentialite`, `/cgu`) |
| **N**on-compliance (non-conformité) | RGPD, lois africaines (CI, SN, NG, KE, ZA…) | Suppression du compte en libre-service ; à compléter par les déclarations nationales (voir MISE_EN_SERVICE.md) |

## Risques résiduels principaux

1. **Compromission du serveur.** Les secrets sont dans `.env` : droits 600, compte `deploy`, pare-feu, fail2ban, SSH par clé. Une sauvegarde hors du serveur (rclone) limite la perte.
2. **Adresse e-mail et numéro WhatsApp non vérifiés.** Prévoir une confirmation (voir AUDIT_SECURITE.md).
3. **Fournisseurs externes.** IA, SMTP, Meta et paiements : leur propre sécurité, et les accords contractuels avec chacun.
4. **Absence de test d'intrusion indépendant.** À faire avant l'ouverture commerciale.
