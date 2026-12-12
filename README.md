# SikaTenders — veille des marchés publics pour les PME africaines

Chaque matin, SikaTenders lit les appels d'offres publiés en Afrique, sur plus de 70 sources :
- les portails officiels des **54 pays** ;
- les communautés régionales (CEDEAO, EAC, SADC, COMESA…) ;
- les bailleurs (Banque mondiale, BAD, ONU, BCEAO, BOAD, BEAC…).

Pour chaque PME abonnée, la plateforme ne garde que les avis qui correspondent à son métier. Elle lui envoie un **résumé** et la **check-list des pièces à fournir**, en français ou en anglais, par e-mail, WhatsApp ou Telegram. Chaque entreprise paie un abonnement mensuel par Mobile Money ou par carte.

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

## Développement

```bash
python -m venv .venv && . .venv/bin/activate
make install test        # 15 tests
make demo run            # http://localhost:8000 — demo@sikatenders.com / demo12345
make veille s="worldbank-africa za-etenders"
```

## Mise en production sur un VPS

**Une seule fois :**
1. Prenez un VPS Ubuntu 24.04, avec 4 Go de RAM au minimum (8 Go si DeerFlow tourne dessus).
2. Lancez le script de préparation en root :
   ```bash
   curl -fsSL https://raw.githubusercontent.com/<compte>/<depot>/main/deploy/scripts/bootstrap_vps.sh -o bootstrap.sh
   sudo bash bootstrap.sh --domain sikatenders.com --email vous@exemple.com --repo <compte>/<depot>
   ```
   Le script installe Docker, le pare-feu, fail2ban, les mises à jour automatiques, la mémoire d'échange (swap), l'utilisateur `deploy`, le fichier `.env` avec ses secrets générés et les sauvegardes quotidiennes. À la fin, il affiche la clé SSH à donner à GitHub.
3. **DNS :** créez deux enregistrements A, `sikatenders.com` et `www`, qui pointent vers l'IP du VPS.
4. **GitHub → Settings → Secrets → Actions :** ajoutez `VPS_HOST`, `VPS_USER` (= `deploy`) et `VPS_SSH_KEY`. Dans *Variables*, ajoutez `SIKA_DOMAIN`.
5. Complétez `/opt/sikatenders/.env` : clés LLM, SMTP, paiements, WhatsApp.
6. Facultatif : installez DeerFlow avec `sudo -u deploy /opt/sikatenders/scripts/install_deerflow.sh`.

**Ensuite, chaque `git push` sur `main` :**
1. Lance le lint, les tests, puis les migrations sur un vrai PostgreSQL.
2. Construit l'image Docker et la publie sur GHCR.
3. Sur le VPS : sauvegarde, migrations, redémarrage, puis contrôle de santé.
4. **Revient automatiquement à la version précédente** si le contrôle échoue.

Le certificat HTTPS est obtenu et renouvelé automatiquement par Caddy.

| Opération | Commande (sur le VPS, dans `/opt/sikatenders`) |
|---|---|
| État des services | `SIKA_IMAGE=$(cat .current_image) docker compose -f docker-compose.prod.yml ps` |
| Journaux | `… logs -f web scheduler` |
| Veille manuelle | `… exec scheduler python -m app.pipeline` |
| Santé des portails | `… exec scheduler python -m app.check_sources` |
| Sauvegarde / restauration | `./scripts/backup.sh` · `./scripts/restore.sh backups/<fichier>` |
| Revenir à une version | `./scripts/deploy.sh ghcr.io/<compte>/<depot>:<sha>` (voir `.deploy_history`) |

## Avant le lancement commercial

1. **Portails.** Lancez `python -m app.check_sources` depuis le VPS.
   - Les sources marquées `verified: false` sont à confirmer : les adresses des portails changent souvent.
   - Les pays sans portail connu sont désactivés (`enabled: false`) en attendant une adresse.
   - En attendant, ils restent couverts par la Banque mondiale, la BAD et l'ONU.
2. **Conditions d'utilisation.** Respectez celles de chaque portail. Le robot s'identifie (`SikaTendersBot`), ne lit que des pages publiques et ne se connecte à aucun compte.
3. **Paiements.** Vérifiez dans la documentation de CinetPay le calcul de la signature `x-token`. Le code revérifie de toute façon chaque paiement auprès du prestataire avant d'activer un abonnement.
4. **WhatsApp.** Pour écrire à un client au-delà de 24 heures après son dernier message, il faut un modèle de message approuvé par Meta.
5. **Données personnelles.** Déclarez le traitement auprès de l'autorité du pays où la société est établie, et publiez des CGU et une politique de confidentialité.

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
