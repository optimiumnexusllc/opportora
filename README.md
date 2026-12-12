<p align="center">
  <img src="app/static/favicon.svg" width="72" alt="">
</p>

<h1 align="center">Opp<span>or</span>tora</h1>

<p align="center"><strong>L'or des marchés publics africains</strong><br>
<em>Africa's tender opportunities, every morning.</em></p>

<p align="center">
  <a href="../../actions/workflows/deploy.yml"><img src="../../actions/workflows/deploy.yml/badge.svg" alt="Déploiement"></a>
  <a href="../../actions/workflows/security.yml"><img src="../../actions/workflows/security.yml/badge.svg" alt="Sécurité"></a>
  <a href="../../actions/workflows/mobile.yml"><img src="../../actions/workflows/mobile.yml/badge.svg" alt="Application mobile"></a>
</p>

Opportora est une plateforme SaaS de veille des appels d'offres, éditée par **OPTIMIUM NEXUS LLC**.

Chaque matin, Opportora lit les appels d'offres publiés en Afrique, sur plus de 70 sources :
- les portails officiels des **54 pays** ;
- les communautés régionales (CEDEAO, EAC, SADC, COMESA…) ;
- les bailleurs (Banque mondiale, BAD, ONU, BCEAO, BOAD, BEAC…).

Pour chaque entreprise abonnée, africaine ou étrangère, la plateforme ne garde que les opportunités qui correspondent à son métier. Elle lui envoie un **résumé** et la **check-list des pièces à fournir**, en français ou en anglais, par e-mail, WhatsApp, Telegram ou notification mobile. Elle met aussi en relation les entreprises locales et étrangères qui veulent répondre ensemble.

| Pour qui | Ce qu'Opportora apporte |
|---|---|
| PME africaines | Les marchés de leur pays, de leur région et des bailleurs, sans passer des heures sur les portails |
| Entreprises étrangères | Les marchés réellement ouverts aux étrangers, les démarches propres aux soumissionnaires étrangers, des partenaires locaux |
| Bureaux d'études et consultants | Les appels à manifestation d'intérêt des bailleurs (Banque mondiale, BAD, ONU) |

> 📘 **Mettre la plateforme en service :** suivez [docs/MISE_EN_SERVICE.md](docs/MISE_EN_SERVICE.md), pas à pas.
> 🔐 **Sécurité :** [SECURITY.md](SECURITY.md).
> 🏷️ **Marque blanche :** [docs/MARQUE_BLANCHE.md](docs/MARQUE_BLANCHE.md).
> ✨ **Ce qui distingue Opportora :** [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md) — coffre-fort des pièces, décision « on y va ou pas », assistant WhatsApp, marchés prévus, attributions et prix de référence, caution de soumission, groupements, rédaction assistée.
> 🔎 **Dernier audit :** [docs/AUDIT.md](docs/AUDIT.md).

## Aperçu

| Accueil | Tableau de bord |
|---|---|
| ![Page d'accueil](docs/captures/accueil.png) | ![Tableau de bord](docs/captures/tableau-de-bord.png) |
| **Fiche : décision, caution, prix de référence** | **Marque blanche : réglage du thème** |
| ![Fiche](docs/captures/fiche-appel-offres.png) | ![Console des marques](docs/captures/marque-theme.png) |
| **Espace de groupement** | **Coffre-fort des pièces** |
| ![Groupement](docs/captures/groupement.png) | ![Coffre-fort](docs/captures/coffre-fort.png) |

## Ouverture internationale

- **Entreprises étrangères vers l'Afrique :**
  - Une entreprise de n'importe quel pays (195 hors d'Afrique) peut s'abonner. Elle est facturée en EUR (zone euro) ou en USD, via Stripe.
  - Chaque avis est classé « ouvert aux étrangers », « réservé aux nationaux » ou « à vérifier » (`app/engines/openness.py`).
  - Les avis réservés aux entreprises nationales ne sont jamais envoyés à une entreprise étrangère.
  - La check-list ajoute les démarches propres aux soumissionnaires étrangers : apostille, attestations du pays d'origine, caution confirmée par une banque locale, éligibilité selon les règles du bailleur.
- **Mise en relation (formules Pro et Entreprise) :**
  - Les entreprises qui le souhaitent apparaissent dans un annuaire, avec seulement leur nom, pays, secteurs et présentation.
  - Sur chaque appel d'offres, la plateforme propose des partenaires locaux à l'entreprise étrangère, et des partenaires étrangers à la PME africaine.
  - La demande de mise en relation part par e-mail. Les coordonnées ne sont jamais publiées. Limite : 10 demandes par jour.
- **PME africaines vers l'international (formule Entreprise) :**
  - Option « Afrique + monde » dans le profil.
  - Ajoute les avis de la Banque mondiale hors d'Afrique et ceux de l'ONU.

## Architecture

```
                    ┌──────── Planificateur : 06:07 GMT, du lundi au samedi ────────┐
 sources.yaml ─► COLLECTE ───────────────► ANALYSE ──────────────► RAPPROCHEMENT ─► ENVOI
 (73 sources)    • API Banque mondiale       • DeerFlow (lit le       score 0-100 :     e-mail FR/EN
                 • API OCDS (eTenders…)        dossier complet)       secteurs, pays,   WhatsApp
                 • HTTP (pages simples)      • LLM direct             mots-clés,        Telegram
                 • Browser-Use (portails     • Règles hors ligne      montant en USD,
                   JavaScript)                 (filet de sécurité)    délai
                 dédoublonnage SHA-256       FR + EN, 20+ monnaies
                                     ▼
                PostgreSQL multi-entreprises ◄── Web + API FastAPI (FR/EN) · paiements CinetPay /
                                                 Paystack / Stripe · administration
```

| Élément | Rôle |
|---|---|
| `app/engines/collector_api.py` | API officielles : Banque mondiale (avis des projets en Afrique) et standard OCDS (eTenders Afrique du Sud et tout portail compatible) |
| `app/engines/collector_browseruse.py` | Agent **Browser-Use 1.0.12** pour les portails dynamiques, avec une sortie typée et une navigation limitée au domaine du portail |
| `app/engines/collector_http.py` | Lecture rapide des pages et des dossiers d'appel d'offres en PDF, avec détection des avis en français, anglais et portugais |
| `app/engines/analyzers.py` | `DeerFlowAnalyzer` (Gateway DeerFlow 2.x), `LLMAnalyzer`, `RulesAnalyzer` |
| `app/engines/textutils.py` | Dates en français, anglais et portugais ; montants dans plus de 20 monnaies ; 23 pièces types, dont RCCM, NIU/TIN, attestation fiscale, CNPS/NSSF, caution, BPU/BoQ, B-BBEE et CSD |
| `app/countries.py`, `app/fx.py` | Les 54 pays (région, communautés, monnaie, langue) et la conversion indicative des monnaies en USD |
| `app/billing.py` | Le bon prestataire de paiement pour chaque pays, prix en FCFA, en monnaie locale ou en USD |
| `app/check_sources.py` | Contrôle de santé de chaque portail : joignable ou non, nombre d'avis trouvés |
| `migrations/` | Migrations Alembic de la base de données |
| `deploy/` | Pile de production (Docker, Caddy HTTPS, PostgreSQL) et scripts du VPS |
| `.github/workflows/` | CI, déploiement continu avec retour arrière, contrôle hebdomadaire des portails |

Browser-Use et DeerFlow sont tous deux sous licence MIT et utilisés comme moteurs, sans modification. Browser-Use est une dépendance Python à version fixe. DeerFlow tourne dans sa propre pile, sur le même VPS, sans être exposé à Internet.

## Les briques de la plateforme

| Brique | Où | Rôle |
|---|---|---|
| **Backend + API** | `app/` (FastAPI, PostgreSQL, Redis) | Veille, analyse, rapprochement, envoi, paiements, API web et mobile |
| **Portail client** | `app/templates/` (FR/EN) | Inscription, tableau de bord, fiches d'appels d'offres, profil, partenaires, abonnement, sécurité du compte |
| **Console d'administration** | `/admin` (`app/admin.py`) | Indicateurs, entreprises (formule, prolongation, suspension), utilisateurs (2FA, sessions), appels d'offres, sources et veille, paiements, partenariats, journal d'audit |
| **Marque blanche** | `/admin/marques` (`app/branding.py`, `app/admin_brands.py`) | Une version de la plateforme par partenaire : domaine, thème, logo, textes, tarifs, e-mails, mentions légales, paiements Stripe propres, commission, administrateurs, application mobile — [guide](docs/MARQUE_BLANCHE.md) |
| **Application mobile** | `mobile/` (Expo, Android et iOS) | Alertes push, liste et fiches des appels d'offres, suivi des candidatures |
| **Exploitation** | `install.sh`, `deploy/`, `.github/workflows/` | Installation en une commande, `opportora`, déploiement continu avec retour arrière, sauvegardes chiffrées |

La sécurité est détaillée dans [SECURITY.md](SECURITY.md).

## Développement

```bash
python -m venv .venv && . .venv/bin/activate
make install test        # 27 tests
make demo run            # http://localhost:8000 — demo@opportora.com / Demo-Opportora-2027
make veille s="worldbank-africa za-etenders"
```

## Mise en production sur un VPS (tout-en-un)

Il faut un VPS Ubuntu 24.04 avec 4 Go de RAM au minimum (8 Go avec DeerFlow) et une clé SSH. Lancez ensuite une seule commande :

```bash
curl -fsSL https://raw.githubusercontent.com/<compte>/<depot>/main/install.sh -o install.sh
sudo bash install.sh --domain opportora.com --email vous@exemple.com --repo <compte>/<depot> \
     --token <jeton GitHub en lecture si le dépôt est privé> --admin-ips "<votre IP>/32" [--with-deerflow]
```

Le script enchaîne, dans l'ordre :
1. la sécurisation du serveur ;
2. la construction de l'image ;
3. le démarrage de toute la pile : PostgreSQL, Redis, application, planificateur et Caddy avec HTTPS automatique ;
4. les migrations ;
5. la création du compte administrateur, avec un mot de passe provisoire affiché.

Il indique ensuite la configuration DNS et les secrets GitHub à créer. On peut le relancer sans risque.

**Ensuite, à chaque `git push` sur `main` :**
1. Contrôles : tests, analyses de sécurité, migrations sur un vrai PostgreSQL, scan de l'image.
2. Publication de l'image.
3. Déploiement : sauvegarde chiffrée, migrations, redémarrage, contrôle de santé.
4. **Retour automatique à la version précédente** si le contrôle échoue.

| Commande `opportora` | Effet |
|---|---|
| `status` · `logs [service]` | État et journaux |
| `update <image>` · `build` · `rollback` | Mise à jour, reconstruction locale, retour arrière |
| `backup` · `restore <fichier>` | Sauvegardes chiffrées |
| `veille [sources]` · `sources` | Veille immédiate, santé des portails |
| `create-admin` · `reset-2fa` · `revoke-sessions <e-mail>` | Gestion des comptes sensibles |

## Avant le lancement commercial

1. **Portails.** Lancez `python -m app.check_sources` depuis le VPS.
   - Les sources marquées `verified: false` sont à confirmer : les adresses des portails changent souvent.
   - Les pays sans portail connu sont désactivés (`enabled: false`) en attendant une adresse.
   - En attendant, ils restent couverts par la Banque mondiale, la BAD et l'ONU.
2. **Conditions d'utilisation.** Respectez celles de chaque portail. Le robot s'identifie (`OpportoraBot`), ne lit que des pages publiques et ne se connecte à aucun compte.
3. **Paiements.** Vérifiez dans la documentation de CinetPay le calcul de la signature `x-token`. Le code revérifie de toute façon chaque paiement auprès du prestataire avant d'activer un abonnement.
4. **WhatsApp.** Pour écrire à un client au-delà de 24 heures après son dernier message, il faut un modèle de message approuvé par Meta.
5. **Données personnelles.** Déclarez le traitement auprès de l'autorité du pays où la société est établie, et publiez des CGU et une politique de confidentialité.

## Licence

Logiciel propriétaire © 2026 OPTIMIUM NEXUS LLC, tous droits réservés (voir [LICENSE](LICENSE)).
Opportora s'appuie sur des logiciels libres, dont Browser-Use et DeerFlow (licence MIT) : leurs licences sont respectées.

## Formules (`app/billing.py`)

| Formule | Zone franc CFA | Zone euro | Autres pays | Couverture |
|---|---|---|---|---|
| Essentiel | 15 000 FCFA | 23 EUR | 25 USD (ou équivalent local) | 1 pays, e-mail |
| Pro | 35 000 FCFA | 55 EUR | 59 USD | 5 pays, WhatsApp, bailleurs, analyse du dossier, partenaires |
| Entreprise | 80 000 FCFA | 125 EUR | 135 USD | 54 pays + monde, partenaires, 10 utilisateurs, accompagnement |

**Encaissement.** Les paiements par carte en USD et en EUR passent par le compte Stripe de la société américaine
(OPTIMIUM NEXUS LLC). Les euros sont convertis en dollars, sauf si un solde et un compte bancaire en EUR sont activés
dans les réglages de règlement Stripe. CinetPay et Paystack demandent en général une société enregistrée dans un pays
qu'ils couvrent : prévoyez une entité locale ou un partenaire de paiement pour le Mobile Money.
