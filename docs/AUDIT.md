# Audit de la plateforme — décembre 2026

Revue complète du code, des parcours et de l'interface, suivie des corrections. Chaque point corrigé est couvert par un test (`tests/`).

## Défauts corrigés

| # | Constat | Gravité | Correction |
|---|---|---|---|
| 1 | Stripe facturait 100 fois le prix en franc CFA : XOF et XAF n'ont pas de centimes chez Stripe. | Critique | `billing.stripe_amount()` et liste des monnaies sans décimales. |
| 2 | Un nouvel abonné ne voyait rien avant la veille du lendemain, même si des marchés ouverts lui correspondaient. | Élevée | `pipeline.backfill_company()` à l'inscription et après chaque modification du profil. |
| 3 | Aucun rappel avant la date limite d'un marché suivi. | Élevée | Rappel à J-3 (marchés suivis, ou très pertinents jamais ouverts), envoyé une seule fois. |
| 4 | Aucun rappel avant la fin de l'essai gratuit. | Élevée | Rappel à J-3, une seule fois par abonnement. |
| 5 | Le message d'erreur du profil était lu dans l'adresse de la page : un lien piégé pouvait afficher un texte arbitraire. | Moyenne | Codes d'erreur sur liste blanche, textes traduits côté serveur. |
| 6 | Déconnexion par simple lien (GET) : un site tiers pouvait déconnecter l'utilisateur. | Moyenne | Déconnexion en POST avec jeton CSRF. |
| 7 | Erreurs affichées en JSON brut dans le navigateur. | Moyenne | Page d'erreur aux couleurs de la marque (401, 403, 404, 405, 429) ; l'API garde le JSON. |
| 8 | Pas d'acceptation explicite des CGU à l'inscription. | Moyenne | Case obligatoire, date d'acceptation conservée. |
| 9 | Raisons de pertinence enregistrées en français : illisibles pour un client anglophone. | Moyenne | Raisons stockées en codes, traduites à l'affichage (les anciennes restent lisibles). |
| 10 | Tableau de bord sans filtre, trié par identifiant. | Moyenne | Vues par étape (à examiner, suivis, déposés, clos, écartés), tri par date limite, pertinence ou date, filtre par pays, compteurs. |
| 11 | Check-list impossible à cocher. | Moyenne | Pièces cochables, progression, enregistrement en arrière-plan (fonctionne aussi sans JavaScript). |
| 12 | E-mail quotidien : codes pays au lieu des noms, pas d'en-tête de désinscription. | Faible | Noms de pays, `List-Unsubscribe`, bouton d'accès à la fiche. |
| 13 | Indicateur « entreprises étrangères » de la console calculé d'après la devise. | Faible | Calcul d'après le pays du siège. |
| 14 | Limiteur de débit en mémoire sans purge : mémoire croissante avec le nombre d'adresses IP. | Faible | Purge périodique des clés inactives. |
| 15 | Ni `robots.txt`, ni plan du site, ni manifeste d'application web. | Faible | Les trois, propres à chaque domaine. |
| 16 | Accessibilité : pas de lien d'évitement, focus peu visible, cases sans libellé. | Faible | Lien « Aller au contenu », focus visible, libellés et rôles ARIA, contrastes vérifiés. |
| 17 | Messages Telegram en Markdown : un nom d'entreprise contenant `*` ou `_` cassait l'envoi. | Faible | Texte brut. |
| 18 | L'or de la charte (#C9971C) n'atteignait pas le contraste minimal de 3:1 sur blanc. | Faible | Or #B07F12 (3,57:1). |

## Nouveautés

- **Marque blanche complète** : voir [MARQUE_BLANCHE.md](MARQUE_BLANCHE.md).
- **Nouvelle charte et nouvelles interfaces** : voir ci-dessous.
- **Migration 0004** : marques, domaines, images ; rattachement des entreprises, utilisateurs et paiements à une marque ; suivi de la check-list et des rappels. Toutes les colonnes ajoutées ont une valeur par défaut côté serveur.

## Charte graphique

Principe : **le dossier, pas la brochure**. Un appel d'offres est une pièce administrative ; l'interface le traite comme tel.

| Élément | Choix |
|---|---|
| Encre | #14213D, bleu nuit des documents officiels |
| Papier | #F6F7F9 ; documents sur #FFFFFF |
| Action | #0F6E5C, vert profond |
| Distinction | #B07F12, l'or d'Opportora, réservé au logo, au cachet « ouvert aux étrangers » et aux mises en avant |
| Alerte | #B42318, dates limites proches et erreurs |
| Police | Public Sans (fonte publique du gouvernement américain, libre), chiffres en largeur fixe pour les montants et les dates |

Pièce maîtresse de l'accueil : un avis d'appel d'offres mis en page comme un document, avec son cachet, son compte à rebours et sa check-list.

Les pages client utilisent une coquille avec barre latérale, des registres en lignes plutôt que des cartes identiques, des sections de réglages à deux colonnes, des ombres absentes sauf sur l'avis d'accueil. Toutes les couleurs, la police, les arrondis et la densité sont des variables de thème : une marque blanche les remplace sans toucher au code.

## Vérifications

- 38 tests automatisés (API, sécurité, international, console, marque blanche).
- `ruff`, `bandit -ll`, `pip-audit` : aucune alerte.
- `actionlint` et `shellcheck` : aucune alerte.
- Migrations rejouées sur PostgreSQL 16 (montée, descente, remontée) ; `alembic check` sans écart.
- Application mobile : vérification TypeScript et export Android.
- Rendu contrôlé sur ordinateur (1360 px) et téléphone (390 px).
