# Audit de sécurité — 13 décembre 2026

Audit complet d'Opportora, puis correction de chaque faille confirmée, un test de non-régression par correction (`tests/test_audit_securite.py`).

| Élément | Valeur |
|---|---|
| Périmètre | Backend FastAPI, portail web (Jinja2), console d'administration, marque blanche, API mobile, assistant WhatsApp, collecteurs, intégrations IA, paiements, scripts d'installation, workflows GitHub Actions, application mobile Expo |
| Méthode | Revue manuelle guidée par la méthode « spec-security-review » (SAST, SCA, contrôle d'accès route par route, XSS de la source au rendu, chaîne d'approvisionnement, IA) et l'OWASP ASVS 5.0 |
| Outils | Inventaire automatique des 136 routes (couples chemin et méthode) et de leurs dépendances d'authentification, pip-audit, npm audit, bandit, ruff, ShellCheck, actionlint, 130 tests automatisés |

## Résumé

- **19 constats** : 3 graves, 10 moyens, 6 faibles.
- **18 sont corrigés et testés.** Le dernier (F6, outillage de construction Expo) n'est pas embarqué dans l'application et reste suivi par Dependabot.
- Six points restent ouverts, par choix assumé ou comme chantiers à planifier : voir « Restent ouverts ».
- Aucune vulnérabilité connue dans les dépendances : 99 paquets Python (agents compris) et l'application mobile en production.
- Les 3 alertes modérées de npm concernent l'outillage de construction d'Expo, qui n'est pas embarqué dans l'application.

Ce rapport ne prouve pas l'absence d'autres failles. Un test d'intrusion indépendant reste recommandé avant l'ouverture commerciale.

## Constats et corrections

### Graves

**G1 — Droits d'administrateur obtenus par simple inscription** · SAST, contrôle d'accès · OWASP A01

- **Où :** `app/main.py`, `_signup` (ligne 311 après correction).
- **Faille :** un compte devenait administrateur de la plateforme s'il était le premier créé, ou si son adresse e-mail était égale à `OPP_ADMIN_EMAIL`, alors qu'aucune adresse n'est vérifiée à l'inscription.
  - `install.sh` règle `OPP_ADMIN_EMAIL` sur l'adresse de l'exploitant. Dès que le compte administrateur utilise une autre adresse (`--admin`), n'importe qui pouvait s'inscrire avec l'adresse de l'exploitant et prendre la console.
  - Le site est en ligne quelques secondes avant la création de l'administrateur : un premier inscrit opportuniste pouvait gagner cette course.
- **Correction :** l'inscription ne donne plus jamais de droits. L'administrateur se crée seulement sur le serveur (`opportora create-admin`, ou par `install.sh`).

**G2 — Requêtes forcées côté serveur par le collecteur** · SAST · OWASP A10 (SSRF)

- **Où :** `app/engines/collector_http.py`, `_get`.
- **Faille :** le collecteur suivait tous les liens et toutes les redirections trouvés sur 74 portails tiers, sans filtre ni limite de taille.
  - Une page piégée pouvait faire lire au serveur la base de données, DeerFlow ou les métadonnées de l'hébergeur (`169.254.169.254`). Le contenu lu aurait été recopié dans les fiches visibles des clients.
  - Une réponse géante pouvait épuiser la mémoire.
- **Correction :** nouveau module `app/engines/netguard.py`.
  - Seules les adresses `http(s)` qui résolvent vers des IP publiques sont acceptées, et le contrôle est refait à chaque redirection (5 au plus).
  - Les identifiants dans l'adresse sont refusés.
  - Les réponses sont plafonnées à 15 Mo.
  - La pagination OCDS reste sur le serveur de la source.

**G3 — Certificat SMTP non vérifié** · SAST · OWASP A02

- **Où :** `app/notify.py`, `send_email`.
- **Faille :** `starttls()` sans contexte : Python ne vérifie pas le certificat du serveur. Quelqu'un placé sur le réseau pouvait intercepter les identifiants SMTP, puis envoyer des e-mails au nom de la plateforme.
- **Correction :** `ssl.create_default_context()`, qui vérifie le certificat et le nom du serveur.

### Moyens

| N° | Constat | Où | Correction |
|---|---|---|---|
| M1 | Adresse d'alerte sans contrôle : une liste d'adresses transformait la plateforme en relais d'envoi en masse. Numéros WhatsApp et identifiants Telegram libres | `/app/profil`, `PUT /api/profile` | `clean_channels` (`main.py`, l. 249) : une seule adresse valide (`single_address`), un numéro au format international, un identifiant Telegram valide. Mêmes règles pour l'API (longueurs et montants bornés) |
| M2 | Assistant WhatsApp : le même numéro pouvait être relié à plusieurs entreprises, et le bot choisissait l'une d'elles au hasard | `whatsapp_bot.company_for` | Numéro unique par entreprise. En cas d'ambiguïté (données anciennes), aucune donnée n'est montrée |
| M3 | Injection HTML dans l'e-mail d'acceptation d'un partenariat : nom d'entreprise non échappé, donc lien d'hameçonnage possible aux couleurs de la plateforme. Le lien de l'e-mail était aussi relatif, donc inutilisable | `web_consortia.answer_request` | `send_partner_accepted` (`notify.py`) : échappement, gabarit de la marque, lien absolu. Sujet des e-mails nettoyé des retours à la ligne |
| M4 | Mise en relation : le cloisonnement des marques (« annuaire propre à la marque ») et la désactivation des partenaires n'étaient appliqués qu'à l'affichage, pas à l'envoi d'une demande | `_request_partner` | `can_contact` (`main.py`, l. 635), règle symétrique. L'appel d'offres cité doit faire partie de la sélection du demandeur |
| M5 | Un administrateur de marque pouvait nommer n'importe quel utilisateur, et retirer son administrateur à une autre marque | `admin_brands.add_brand_admin` | Seulement les utilisateurs des entreprises clientes de sa marque, sans toucher aux autres marques |
| M6 | Un administrateur de marque pouvait choisir n'importe quelle adresse d'expéditeur, et envoyer par le serveur SMTP de la plateforme des e-mails au nom d'une banque ou de l'exploitant | `admin_brands._save` | `sender_allowed` : l'adresse doit appartenir à un domaine vérifié de la marque (l'opérateur de la plateforme n'est pas limité) |
| M7 | Double authentification : un code pouvait resservir pendant sa minute de validité, et la limite d'essais était seulement par adresse IP | `check_second_factor`, `/app/securite/2fa` | `totp_accepts` (`main.py`, l. 369) : code à usage unique, et 20 essais par compte toutes les 15 minutes, en plus de la limite par adresse IP |
| M8 | OCR : une page PDF aux dimensions géantes était rendue sans plafond, ce qui pouvait épuiser la mémoire. Caddy coupait aussi les dossiers au-delà de 12 Mo, alors que l'application en accepte 25 | `gonogo.ocr_pdf`, `deploy/Caddyfile` | `ocr_scale` : au plus 3 500 pixels de côté. Caddy accepte 26 Mo pour le dépôt d'un dossier, 12 Mo ailleurs |
| M9 | Webhook Stripe d'une marque : son secret pouvait valider le paiement d'une autre marque ou de la plateforme. Montant et devise n'étaient pas contrôlés | `stripe_webhook` | `stripe_event_matches` (`main.py`, l. 792) : bon compte Stripe, bon montant, bonne devise. Un écart est consigné au journal d'audit |
| M10 | Dépendances non verrouillées (`>=`), sans empreinte : chaque construction pouvait installer d'autres versions, y compris une version piégée publiée entre-temps | `requirements*.txt`, `Dockerfile` | `requirements.lock` et `requirements-agents.lock` avec empreintes SHA-256, installés avec `--require-hashes` dans l'image et dans la CI. `make lock` pour les recalculer. pip-audit porte sur le fichier verrouillé complet |

### Faibles

| N° | Constat | Correction |
|---|---|---|
| F1 | La déconnexion supprimait le cookie, mais la session restait valable pour qui en avait copié une | Session révoquée côté serveur (table `revoked_sessions`, migration 0014, `auth.revoke_session_token`) |
| F2 | Liens non `http(s)` possibles : adresse d'un avis collecté, liens App Store / Google Play d'une marque, site web d'une entreprise. La politique de sécurité du contenu (CSP) bloquait déjà leur exécution | Filtre `http_url` dans les gabarits, validation `https://` dans la configuration des marques, `safe_website` pour les profils |
| F3 | Cookie anti-CSRF sans préfixe `__Host-` | `__Host-opp_csrf` en HTTPS : il ne peut plus être posé depuis un sous-domaine |
| F4 | Workflow mobile : saisie libre insérée dans une commande, `eas-cli@latest` dans un job qui détient le jeton Expo | Liste de choix passée par variable d'environnement, `eas-cli@28.3.1` épinglé |
| F5 | Erreur 500 à l'export Word si le texte contient des caractères de contrôle ; erreur 500 sur un montant mal saisi dans le profil | Caractères filtrés ; montants lus par `_num` |
| F6 | Outillage Expo : 3 alertes modérées (minimatch, via `@expo/fingerprint`) | Non embarqué dans l'application. Suivi par Dependabot |

### Restent ouverts (choix assumés ou chantiers)

| Sujet | Risque résiduel | Recommandation |
|---|---|---|
| Adresse e-mail non vérifiée à l'inscription | Faible depuis G1 et M1 : on peut s'inscrire avec l'adresse d'un tiers, ce qui lui envoie des alertes non sollicitées (10 inscriptions par heure et par adresse IP) | Lien de confirmation avant la première alerte |
| Numéro WhatsApp non vérifié | Faible : unicité imposée, et l'identité de l'expéditeur est garantie par Meta | Code de confirmation envoyé par WhatsApp |
| Inscription : message « compte existant » | Énumération des comptes, limitée par le plafond d'inscriptions | Compromis d'ergonomie assumé |
| Actions GitHub officielles épinglées par version majeure, pas par empreinte | Faible | Dependabot (déjà configuré) les maintient ; à épingler par SHA si la politique de l'entreprise l'exige |
| Tarifs d'une marque blanche librement fixés par son administrateur | Question commerciale, pas de sécurité | Prix plancher contractuel, si besoin |
| Changement de `OPP_SECRET_KEY` | Les secrets chiffrés (2FA, coffre-fort, clés Stripe des marques) deviennent illisibles | Ne jamais la changer sans procédure de migration ; elle est sauvegardée avec `.env` |

## Contrôle d'accès, route par route

Les 136 routes (couples chemin et méthode) ont été recensées automatiquement avec leurs dépendances (authentification, CSRF, rôle), puis chaque fonction a été relue.

| Famille | Routes | Contrôle vérifié |
|---|---|---|
| Portail client `/app/*` | 38 | Session obligatoire. Chaque objet est filtré par `company_id` : correspondances, coffre-fort, dossiers, brouillons, cautions. Groupements : appartenance obligatoire, actions sensibles réservées au chef de file. CSRF sur toutes les modifications |
| API `/api/*` | 24 | Jeton Bearer ou cookie en lecture seule. Mêmes filtres par entreprise. Administration par `admin_user` |
| Console `/admin/*` | 21 | `admin_web` (404 pour les autres comptes, double authentification exigée en production) |
| Marques `/admin/marques/*` | 19 | `brand_access` : l'administrateur d'une marque ne voit qu'elle. Réglages réservés à la plateforme : commission, mention « propulsé par » |
| Webhooks | 6 | Signatures HMAC (Stripe, Paystack, Meta). CinetPay et Paystack revérifiés auprès du prestataire. Stripe lié au bon compte, au bon montant et à la bonne devise |
| Publiques | 28 | Pages publiques, feuilles de style et images des marques. Inscription, connexion, réinitialisation et liens de caution : limites de débit. Jetons à usage unique ou haché en base. Réponse identique que le compte existe ou non (mot de passe oublié) |

## IA et agents

| Point | Constat |
|---|---|
| Injection d'instructions par un avis ou un dossier | Les consignes au modèle interdisent d'exécuter les instructions des documents. Les sorties sont typées et filtrées (critères de décision) puis affichées comme du texte échappé. Aucun outil n'est confié au modèle, qui n'a donc aucun moyen d'agir ou de faire sortir des données |
| Agent de navigation (Browser-Use) | Limité au domaine du portail (`allowed_domains`), avec un nombre d'étapes et une durée plafonnés |
| Données envoyées aux fournisseurs d'IA | Avis publics, dossiers d'appel d'offres, nom et secteurs de l'entreprise. Aucune donnée personnelle de contact. À couvrir par un accord de traitement avec le fournisseur choisi |
| Rendu des sorties de l'IA | Échappement automatique de Jinja2. Aucun rendu HTML de texte produit par l'IA |

## Synthèse de la vérification

1. **Contrôles réussis :**
   - les 136 routes relues ;
   - tous les points d'affichage HTML (`|safe`, e-mails construits à la main) et les liens ;
   - toutes les intégrations sortantes : paiements, WhatsApp, Telegram, Expo, IA, collecteurs ;
   - pip-audit sur les 99 paquets verrouillés ;
   - npm audit, bandit, ShellCheck, actionlint ;
   - 130 tests, dont 23 nouveaux ;
   - migration 0014 en aller-retour sur PostgreSQL avec `alembic check`.
2. **Contrôles repris** après le premier passage :
   - inventaire des routes incluses par les sous-routeurs (FastAPI les charge à la demande), refait route par route ;
   - test de la double authentification rendu déterministe.
3. **Constats apparus à la reprise :** M8 (limite Caddy de 12 Mo) et F5.
4. **Confiance partielle :**
   - validation du Caddyfile modifié : pas de Caddy disponible ici, elle est faite par le test d'installation de bout en bout dans GitHub Actions ;
   - code de Browser-Use et de DeerFlow : non audité, ce sont des dépendances épinglées.
5. **Non couvert :**
   - test d'intrusion dynamique sur un serveur réel ;
   - configuration des comptes chez les prestataires (Stripe, Meta, SMTP) ;
   - sécurité physique et organisationnelle.
6. **Raisons :** pas d'accès à un serveur de production ni aux comptes des prestataires depuis cet environnement.
7. **Faux positifs écartés :**
   - noms de fichiers dans `Content-Disposition` : déjà nettoyés ;
   - jetons de caution dans l'adresse : aléatoires, hachés en base, valables 30 jours ;
   - CSRF par double soumission : cookie `SameSite=Strict` ;
   - `--forwarded-allow-ips '*'` de gunicorn : seul Caddy atteint le conteneur.
8. **Confiance globale :** élevée sur le code de l'application ; moyenne sur l'exploitation réelle, d'où le test d'intrusion recommandé.

Toutes les catégories de l'OWASP Top 10 ont été examinées (A01 à A10) ; aucune n'a été écartée.

## Contre-expertise (13/12/2026)

Seconde passe avec la grille finecomb, sur les dimensions que l'audit ci-dessus ne couvrait pas : temps et horloges (17), concurrence (18), états et transactions (12, 23).

| # | Constat | Gravité | Correction | Test |
| --- | --- | --- | --- | --- |
| C1 | Une date limite sans heure (« 20/01/2027 ») était enregistrée à 00:00 UTC : le jour même de la clôture, le marché était classé expiré, retiré des correspondances et des alertes, et le rappel J-3 partait un jour trop tôt. | Moyenne (fonctionnelle) | `textutils.end_of_day` : une date limite sans heure vaut jusqu'à 23:59:59 UTC, pour le texte des avis comme pour les API (Banque mondiale, OCDS). Les heures données par la source sont gardées. | `tests/test_veille_temps.py` |
| C2 | Deux veilles pouvaient tourner en même temps (planificateur, bouton de la console, `POST /api/admin/run`) : mêmes avis insérés deux fois (échec sur la contrainte d'unicité) et alertes ou rappels envoyés deux fois. `max_instances=1` ne protégeait que le planificateur. | Moyenne (intégrité, envoi en double) | `pipeline.single_run` : verrou consultatif PostgreSQL tenu par une connexion dédiée (un verrou de session appartient à la connexion) ; une veille lancée pendant une autre est ignorée et journalisée. | `tests/test_veille_temps.py` (dont un test sur PostgreSQL réel) |

Le scan multi-agents Claude Security n'a pas été lancé dans cette passe : il demande une confirmation explicite de son coût en temps et en jetons.
