<p align="center">
  <img src="app/static/favicon.svg" width="72" alt="">
</p>

<h1 align="center">Opportora</h1>

<p align="center"><strong>L'or des marchés publics africains</strong><br>
<em>Africa's tender opportunities, every morning.</em></p>

<p align="center">
  <a href="../../actions/workflows/ci.yml"><img src="../../actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="../../actions/workflows/security.yml"><img src="../../actions/workflows/security.yml/badge.svg" alt="Sécurité"></a>
  <a href="../../actions/workflows/install-test.yml"><img src="../../actions/workflows/install-test.yml/badge.svg" alt="Installation de bout en bout"></a>
  <a href="../../actions/workflows/deploy.yml"><img src="../../actions/workflows/deploy.yml/badge.svg" alt="Déploiement"></a>
  <a href="../../actions/workflows/mobile.yml"><img src="../../actions/workflows/mobile.yml/badge.svg" alt="Application mobile"></a>
</p>

<p align="center">
  <a href="#aperçu">Aperçu</a> ·
  <a href="#ce-qui-distingue-opportora">Fonctions</a> ·
  <a href="#mise-en-production-en-une-commande">Installation</a> ·
  <a href="#développement">Développement</a> ·
  <a href="#documentation">Documentation</a>
</p>

Opportora est une plateforme SaaS de veille des appels d'offres publics, éditée par **OPTIMIUM NEXUS LLC**.

Chaque matin, elle lit les avis publiés sur **74 sources** :
- les portails officiels des **54 pays africains** ;
- les communautés régionales (CEDEAO, CEMAC, EAC, SADC, COMESA…) ;
- les bailleurs (Banque mondiale, BAD, ONU, BOAD, BEAC…).

Chaque entreprise abonnée ne reçoit que les avis de son métier, avec un résumé et la liste des pièces à fournir. Les envois se font en français ou en anglais, par e-mail, WhatsApp, Telegram ou notification mobile.

Opportora accompagne ensuite l'entreprise jusqu'au dépôt :
- décision de candidater ou non ;
- pièces administratives toujours à jour ;
- caution de soumission ;
- partenaires pour un groupement ;
- documents de l'offre prêts à signer.

<p align="center"><img src="docs/captures/tableau-de-bord.png" alt="Tableau de bord : les appels d'offres sélectionnés pour l'entreprise, avec leur date limite et leur pertinence"></p>

## Pour qui

| Public | Ce qu'Opportora apporte |
|---|---|
| **PME africaines** | Les marchés de leur pays, de leur région et des bailleurs, sans passer des heures sur les portails |
| **Entreprises étrangères** | Les marchés réellement ouverts aux étrangers, les démarches à prévoir et des partenaires locaux |
| **Bureaux d'études et consultants** | Les appels à manifestation d'intérêt de la Banque mondiale, de la BAD et de l'ONU |
| **Chambres de commerce, banques, fédérations** | Leur propre plateforme de veille, à leurs couleurs et sur leur domaine (marque blanche) |

## Comment ça marche

1. **Collecte.** Chaque nuit, les portails sont lus par API, par lecture directe des pages et, pour les portails complexes, par un agent de navigation IA (Browser-Use).
2. **Analyse.** Pour chaque avis, l'analyse dégage l'objet, l'acheteur, le montant, la date limite, l'ouverture aux étrangers et les pièces exigées. Elle est faite par DeerFlow, par un modèle d'IA ou, à défaut, par des règles hors ligne.
3. **Rapprochement.** Chaque avis reçoit un score de 0 à 100 par entreprise. Le score tient compte des secteurs, des pays, des mots-clés, du montant, du délai et de l'ouverture aux étrangers.
4. **Envoi.** Un seul message par jour, et seulement s'il y a du nouveau. L'entreprise suit ensuite chaque marché depuis son espace.

## Ce qui distingue Opportora

| Fonction | Pour l'entreprise |
|---|---|
| **Décision « on y va ou pas »** | Un verdict argumenté : éligibilité, délai, chiffre d'affaires, expérience, caution, pièces. Il s'appuie sur l'avis ou sur le dossier déposé en PDF, y compris scanné |
| **Coffre-fort des pièces** | Attestations déposées une fois, chiffrées, reconnues dans chaque check-list, avec une alerte avant expiration |
| **Marchés prévus** | Les marchés inscrits aux plans de passation, des mois avant la publication de l'avis |
| **Attributions** | Qui a gagné quoi, chez quel acheteur, à quel prix : prix de référence et concurrents probables |
| **Caution de soumission** | Montant exigé, banques et assureurs partenaires, demande de cotation en un clic |
| **Espace de groupement** | Pièces réparties entre partenaires, parts du groupement, échanges, suivi jusqu'au dépôt |
| **Rédaction assistée** | Lettre de soumission, déclaration sur l'honneur, pouvoir, offre technique et accord de groupement, en Word |
| **Assistant WhatsApp** | Liste des marchés, fiches, pièces et questions libres, y compris en note vocale |
| **Supervision des sources** | Les portails qui changent ou tombent sont repérés et confiés à l'agent de navigation IA |

Le détail de chaque fonction : [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md).

## Aperçu

Toutes les captures sont générées automatiquement à partir de données de démonstration fictives, avec `make captures`.

### Site public et inscription

| Accueil | Tarifs |
|---|---|
| ![Page d'accueil](docs/captures/accueil.png) | ![Tarifs mensuels par entreprise](docs/captures/tarifs.png) |
| **Inscription** | **Marque blanche « Sahel Marchés »** |
| ![Inscription](docs/captures/inscription.png) | ![Site d'une marque blanche](docs/captures/marque-sahel-accueil.png) |

### Décider et préparer l'offre

| Fiche d'un appel d'offres | Décision « on y va ou pas » |
|---|---|
| ![Fiche : résumé, caution, prix de référence](docs/captures/fiche-appel-offres.png) | ![Verdict argumenté](docs/captures/decision.png) |
| **Coffre-fort des pièces** | **Rédaction assistée** |
| ![Coffre-fort](docs/captures/coffre-fort.png) | ![Lettre de soumission](docs/captures/redaction.png) |
| **Espace de groupement** | **Caution de soumission** |
| ![Groupement](docs/captures/groupement.png) | ![Cautions](docs/captures/cautions.png) |

### Anticiper et connaître le marché

| Marchés prévus | Attributions et prix de référence |
|---|---|
| ![Marchés prévus](docs/captures/marches-prevus.png) | ![Attributions](docs/captures/attributions.png) |
| **Partenaires** | **Profil de veille** |
| ![Demandes de mise en relation](docs/captures/partenaires.png) | ![Profil de veille et capacité](docs/captures/profil.png) |

### Console d'administration

| Vue d'ensemble | Sources et veille |
|---|---|
| ![Vue d'ensemble](docs/captures/admin.png) | ![Supervision des sources](docs/captures/admin-sources.png) |
| **Marques blanches** | **Réglage du thème d'une marque** |
| ![Marques](docs/captures/marques.png) | ![Thème avec aperçu en direct](docs/captures/marque-theme.png) |

### Sur téléphone

<p align="center">
  <img src="docs/captures/mobile-tableau-de-bord.png" width="260" alt="Tableau de bord sur téléphone">
  &nbsp;&nbsp;
  <img src="docs/captures/mobile-fiche.png" width="260" alt="Décision sur téléphone">
</p>

Les autres écrans (abonnement, sécurité du compte, entreprises) sont dans [docs/captures](docs/captures).

## Les briques de la plateforme

| Brique | Où | Rôle |
|---|---|---|
| **Backend et API** | `app/` (FastAPI, PostgreSQL, Redis) | Veille, analyse, rapprochement, envois, paiements, API web et mobile |
| **Portail client** | `app/templates/` (FR/EN) | Tableau de bord, fiches, décision, coffre-fort, marchés prévus, attributions, cautions, groupements, rédaction, abonnement, sécurité |
| **Console d'administration** | `/admin` | Indicateurs, entreprises, utilisateurs, appels d'offres, sources et veille, plans de passation, attributions, cautions, paiements, partenariats, journal d'audit |
| **Marque blanche** | `/admin/marques` | Une plateforme par partenaire : domaine, thème, logo, textes, tarifs, e-mails, mentions légales, paiements, commission, administrateurs — [guide](docs/MARQUE_BLANCHE.md) |
| **Application mobile** | `mobile/` (Expo, Android et iOS) | Alertes push, appels d'offres, suivi des candidatures |
| **Exploitation** | `install.sh`, `deploy/`, `.github/workflows/` | Installation en une commande, outil `opportora`, déploiement continu, sauvegardes chiffrées |

<details>
<summary><strong>Architecture détaillée</strong></summary>

```
                    ┌──────── Planificateur : 06:07 GMT, du lundi au samedi ────────┐
 sources.yaml ─► COLLECTE ───────────────► ANALYSE ──────────────► RAPPROCHEMENT ─► ENVOI
 (74 sources)    • API Banque mondiale       • DeerFlow (lit le       score 0-100 :     e-mail FR/EN
                 • API OCDS (eTenders…)        dossier complet)       secteurs, pays,   WhatsApp
                 • HTTP (pages simples)      • LLM direct             mots-clés,        Telegram
                 • Browser-Use (portails     • Règles hors ligne      montant en USD,   push mobile
                   JavaScript)                 (filet de sécurité)    délai
                 dédoublonnage SHA-256       FR + EN, 20+ monnaies
                                     ▼
                PostgreSQL multi-entreprises ◄── Web + API FastAPI (FR/EN) · paiements CinetPay /
                                                 Paystack / Stripe · administration · marques blanches
```

| Élément | Rôle |
|---|---|
| `app/engines/collector_api.py` | API officielles : Banque mondiale et standard OCDS (eTenders Afrique du Sud et tout portail compatible) |
| `app/engines/collector_browseruse.py` | Agent **Browser-Use 1.0.12** pour les portails dynamiques, avec une sortie typée et une navigation limitée au domaine du portail |
| `app/engines/collector_http.py` | Lecture des pages et des dossiers en PDF, avec détection des avis en français, anglais et portugais |
| `app/engines/analyzers.py` | `DeerFlowAnalyzer` (Gateway DeerFlow 2.x), `LLMAnalyzer`, `RulesAnalyzer` |
| `app/engines/textutils.py` | Dates en trois langues, montants dans plus de 20 monnaies, 23 pièces types (RCCM, NIU/TIN, attestations fiscales et sociales, caution, BPU/BoQ…) |
| `app/countries.py`, `app/fx.py` | Les 54 pays (région, communautés, monnaie, langue) et la conversion indicative en USD |
| `app/billing.py` | Le bon prestataire de paiement pour chaque pays, prix en FCFA, en monnaie locale, en EUR ou en USD |
| `app/gonogo.py`, `app/vault.py`, `app/plans.py`, `app/awards.py`, `app/bonds.py`, `app/consortia.py`, `app/drafting.py` | Les fonctions de préparation de l'offre |
| `app/whatsapp_bot.py` | Assistant WhatsApp |
| `migrations/` | Migrations Alembic de la base de données |

Browser-Use et DeerFlow sont sous licence MIT. Ils sont utilisés comme moteurs, sans modification :
- Browser-Use est une dépendance Python à version fixe ;
- DeerFlow tourne dans sa propre pile, sur le même serveur, sans être exposé à Internet.
</details>

## Ouverture internationale

- **Entreprises étrangères vers l'Afrique.**
  - Une entreprise de n'importe quel pays peut s'abonner, avec une facturation en EUR ou en USD via Stripe.
  - Chaque avis est classé « ouvert aux étrangers », « réservé aux nationaux » ou « à vérifier ».
  - Un avis réservé aux nationaux n'est jamais envoyé à une entreprise étrangère.
  - La check-list ajoute les démarches propres aux soumissionnaires étrangers : apostille, attestations du pays d'origine, caution confirmée par une banque locale, règles d'éligibilité du bailleur.
- **Mise en relation (formules Pro et Entreprise).**
  - Un annuaire présente les entreprises volontaires : nom, pays, secteurs et présentation seulement.
  - Sur chaque appel d'offres, Opportora propose des partenaires locaux ou étrangers.
  - Les coordonnées ne sont jamais publiées.
  - Une demande acceptée ouvre un espace de groupement.
- **PME africaines vers l'international (formule Entreprise).** L'option « Afrique + monde » ajoute les avis de la Banque mondiale hors d'Afrique et ceux de l'ONU.

## Formules

| Formule | Zone franc CFA | Zone euro | Autres pays | Couverture |
|---|---|---|---|---|
| Essentiel | 15 000 FCFA | 23 EUR | 25 USD (ou équivalent local) | 1 pays, e-mail |
| Pro | 35 000 FCFA | 55 EUR | 59 USD | 5 pays, WhatsApp, bailleurs, analyse du dossier, partenaires |
| Entreprise | 80 000 FCFA | 125 EUR | 135 USD | 54 pays et le monde, 10 utilisateurs, accompagnement |

Prix mensuels par entreprise, essai gratuit de 14 jours sans carte bancaire. Les moyens de paiement :
- Mobile Money via CinetPay (zone franc CFA) ;
- Paystack (Nigeria, Ghana, Kenya, Afrique du Sud) ;
- carte bancaire en USD ou en EUR via le compte Stripe d'OPTIMIUM NEXUS LLC.

## Mise en production en une commande

Prérequis :
- un VPS Ubuntu 24.04 avec 4 Go de RAM (8 Go avec DeerFlow) ;
- votre clé SSH ;
- le DNS du domaine qui pointe vers le serveur.

```bash
curl -fsSL https://raw.githubusercontent.com/optimiumnexusllc/opportora/main/install.sh \
  | sudo bash -s -- --domain opportora.com --email vous@exemple.com
```

Ou, avec le `git clone` explicite :

```bash
sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/optimiumnexusllc/opportora.git /opt/opportora/src
sudo bash /opt/opportora/src/install.sh --domain opportora.com --email vous@exemple.com
```

Le script enchaîne huit étapes :
1. vérifications préalables ;
2. sécurisation du serveur ;
3. code source ;
4. secrets ;
5. image testée par la CI ;
6. démarrage, migrations et HTTPS ;
7. administrateur et tâches planifiées ;
8. bilan de santé.

On peut le relancer sans risque : il répare une installation interrompue sans perte de données. Il est testé chaque semaine sur une machine Ubuntu neuve.

| Commande `opportora` | Effet |
|---|---|
| `doctor` · `status` · `logs` | Bilan de santé complet, état, journaux |
| `update` · `rollback` · `auto-update on` | Mise à jour avec sauvegarde, contrôle de santé et retour automatique en cas d'échec |
| `config` · `config wizard` · `config set CLÉ VALEUR` | Clés des services : IA, e-mails, paiements, WhatsApp |
| `github` | Déploiement continu à chaque `git push` sur `main` |
| `backup` · `backups` · `restore` | Sauvegardes chiffrées et restauration |
| `veille` · `sources` · `create-admin` | Plateforme |

Toutes les commandes, du `git clone` à l'exploitation courante : [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md).

## Développement

```bash
python -m venv .venv && . .venv/bin/activate
make install test        # dépendances verrouillées et tests automatisés
make demo run            # http://localhost:8000 — demo@opportora.com / Demo-Opportora-2027
make veille s="worldbank-africa za-etenders"
make captures            # régénère les captures d'écran de la documentation
```

La CI vérifie à chaque modification :
- les tests, ruff et ShellCheck ;
- les migrations de la base ;
- la sécurité : CodeQL, bandit, pip-audit, gitleaks, Trivy ;
- la construction de l'application mobile ;
- l'installation complète sur un serveur neuf.

## Sécurité

En bref :
- double authentification, exigée pour la console d'administration ;
- sessions révocables ;
- protection CSRF et limites de débit ;
- pièces et secrets chiffrés en base ;
- sauvegardes chiffrées (AES-256, PBKDF2) ;
- en-têtes de sécurité stricts ;
- pare-feu, fail2ban et SSH par clé sur le serveur.

Le détail et la procédure pour signaler une faille : [SECURITY.md](SECURITY.md).

## Avant le lancement commercial

1. **Portails.** Lancez `opportora sources` depuis le serveur. Les sources marquées « à vérifier » sont à confirmer, car les adresses des portails changent souvent. Les pays sans portail connu restent couverts par la Banque mondiale, la BAD et l'ONU.
2. **Conditions d'utilisation.** Respectez celles de chaque portail. Le robot s'identifie (`OpportoraBot`), ne lit que des pages publiques et ne se connecte à aucun compte.
3. **Paiements.** CinetPay et Paystack demandent en général une société enregistrée dans un pays qu'ils couvrent : prévoyez une entité locale ou un partenaire de paiement pour le Mobile Money.
4. **WhatsApp.** Pour écrire à un client plus de 24 heures après son dernier message, il faut un modèle de message approuvé par Meta.
5. **Données personnelles.** Déclarez le traitement auprès de l'autorité compétente.

## Documentation

| Document | Contenu |
|---|---|
| [docs/MISE_EN_SERVICE.md](docs/MISE_EN_SERVICE.md) | Mise en service pas à pas : domaine, serveur, clés, paiements, application mobile, aspects juridiques |
| [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md) | Installation, mises à jour, exploitation : toutes les commandes |
| [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md) | Les neuf fonctions qui distinguent Opportora |
| [docs/MARQUE_BLANCHE.md](docs/MARQUE_BLANCHE.md) | Créer et régler une marque blanche |
| [docs/AUDIT.md](docs/AUDIT.md) | Dernier audit de la plateforme |
| [docs/AUDIT_SECURITE.md](docs/AUDIT_SECURITE.md) | Audit de sécurité : 19 constats, corrections et tests |
| [docs/MODELE_MENACES.md](docs/MODELE_MENACES.md) | Modèle de menaces STRIDE et LINDDUN |
| [docs/CONFORMITE.md](docs/CONFORMITE.md) | Données personnelles : registre des traitements, démarches avant l'ouverture, procédure en cas d'incident |
| [docs/SEO.md](docs/SEO.md) | Référencement : réglages en place, étapes après la mise en ligne, pistes de contenu |
| [SECURITY.md](SECURITY.md) | Mesures de sécurité et signalement des failles |

## Licence

Logiciel propriétaire © 2026 OPTIMIUM NEXUS LLC, tous droits réservés (voir [LICENSE](LICENSE)).

OPTIMIUM NEXUS LLC est une Limited Liability Company de l'État du Delaware (dossier n° 10548558), dont le siège est au 251 Little Falls Drive, Wilmington, DE 19808, États-Unis.

Opportora s'appuie sur des logiciels libres, dont Browser-Use et DeerFlow (licence MIT), dont les licences sont respectées.
