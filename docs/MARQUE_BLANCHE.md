# Marque blanche

| Site d'une marque | Réglage du thème, avec aperçu en direct |
|---|---|
| ![Site « Sahel Marchés »](captures/marque-sahel-accueil.png) | ![Thème](captures/marque-theme.png) |

Une **marque** est une version d'Opportora aux couleurs d'un partenaire : une chambre de commerce, un cabinet de conseil, une banque, une agence de promotion des investissements… Ses clients ne voient qu'elle : son nom, son logo, son domaine, ses tarifs, ses textes, ses e-mails et son application mobile.

La marque **Opportora** est la marque par défaut. Elle répond sur le domaine principal et sert de modèle aux autres.

## Ce qui se règle, marque par marque

Console : **Administration › Marques**, puis une marque. Chaque onglet s'enregistre séparément, est validé avant publication, incrémente la version de la marque et laisse une trace dans le journal d'audit.

| Onglet | Réglages |
|---|---|
| Identité | Nom, état (active ou suspendue), logo pour fond clair, logo pour fond sombre, icône, image de partage sur les réseaux sociaux. Indicateurs : entreprises, abonnés payants, essais, encaissements et commission sur 30 jours. Liste des entreprises clientes. |
| Thème | Six couleurs (encre, fond de page, fond des documents, action, distinction, alerte), police du texte et des titres (5 familles libres de droits, servies par la plateforme), arrondi des angles, densité, style d'en-tête, partie colorée du nom, hauteur du logo. Contrôle de lisibilité WCAG et aperçu en direct. |
| Textes | Signature, titre et texte de la page d'accueil, pied de page, contacts du support, réseaux sociaux. En français et en anglais. |
| Domaines | Domaines personnalisés, vérifiés par un enregistrement DNS TXT. Le certificat HTTPS est émis automatiquement. |
| Fonctions | Inscriptions ouvertes ou fermées, tarifs publics, mise en relation et périmètre de l'annuaire (tout le réseau ou la marque seule), entreprises étrangères, WhatsApp, Telegram, notifications mobiles, langues proposées et langue par défaut, mention « propulsé par Opportora » (réglage réservé à la plateforme). |
| Couverture | Pays proposés, pays et secteurs pré-sélectionnés à l'inscription. |
| Tarifs | Formules proposées, nom et prix de chaque formule en FCFA, USD et EUR, durée de l'essai gratuit et formule pendant l'essai. |
| E-mails | Nom et adresse d'expéditeur, adresse de réponse, pied des e-mails. |
| Mentions légales | Raison sociale, forme, immatriculation, siège, directeur de la publication, hébergeur, droit applicable, clauses complémentaires ajoutées aux CGU. |
| Paiements | Encaissement par la plateforme ou par le compte Stripe de la marque (clés chiffrées, jamais réaffichées), webhook propre à la marque, commission de la plateforme (réglage réservé à la plateforme). |
| Application mobile | Nom de l'application, liens App Store et Google Play. |
| Référencement | Titre et description des pages, masquage aux moteurs de recherche. |
| Administrateurs | Comptes qui gèrent cette marque. |
| Import et export | Configuration complète en JSON (sans les clés de paiement), import validé, retour aux valeurs d'origine section par section. |

## Ce que voit le client d'une marque

- Le site public, l'inscription, la connexion et l'espace client, avec le thème, les textes et le logo de la marque.
- Les e-mails (alerte quotidienne, rappels, mot de passe, mise en relation), envoyés au nom de la marque, avec ses couleurs et ses liens.
- Les liens vers le domaine de la marque, jamais vers celui de la plateforme.
- Le nom de la marque dans son application d'authentification (double authentification).
- Les mentions légales, les CGU et la politique de confidentialité au nom de la société qui exploite la marque.
- Le manifeste d'application web, `robots.txt` et `sitemap.xml` propres au domaine.

## Brancher un domaine

1. Onglet **Domaines** : ajoutez par exemple `appels.partenaire.com`.
2. Chez le registraire du partenaire, créez deux enregistrements :
   - `CNAME appels.partenaire.com → opportora.com` ;
   - `TXT _opportora.appels.partenaire.com → opportora-verify=<jeton affiché>`.
3. Cliquez sur **Vérifier**. Dès que le domaine est vérifié, Caddy accepte d'émettre son certificat (`on_demand_tls`, question posée à `/internal/tls-check`, jamais exposée publiquement).

Un domaine non vérifié, ou celui d'une marque suspendue, affiche la marque par défaut et n'obtient pas de certificat.

## Administrateurs de marque

Un administrateur de marque est un compte client auquel la plateforme confie une marque (onglet **Administrateurs**). Il règle tout ce qui précède pour sa marque, sauf la commission, la mention « propulsé par » et l'état de la marque. Il voit les entreprises de sa marque, en lecture seule. Le reste de la console lui reste fermé (réponse 404). La double authentification lui est imposée en production. Sur le domaine de sa marque, Caddy ne laisse passer que `/admin/marques`.

## Aperçu avant publication

Les boutons **Voir le site** et **Voir l'espace client** ouvrent la plateforme aux couleurs de la marque (paramètre `?apercu=<marque>`, mémorisé une heure). Seuls les administrateurs de la plateforme et ceux de la marque y ont droit ; pour tout autre visiteur, le paramètre est ignoré.

## Encaissement et commission

- **Par la plateforme** : les paiements passent par CinetPay, Paystack ou Stripe de la plateforme. Chaque paiement porte la marque et le taux de commission en vigueur, pour le relevé de reversement.
- **Par le compte Stripe de la marque** : saisissez une clé restreinte (`rk_live_…`, permission « Checkout Sessions : écriture » ; une clé complète `sk_live_…` est acceptée mais déconseillée) et le secret du webhook (`whsec_…`). Dans Stripe, créez le webhook `https://opportora.com/api/billing/stripe/webhook/<marque>` pour les événements `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed` et `checkout.session.expired` (les prélèvements sont confirmés après quelques jours). Les francs CFA (XOF, XAF) sont transmis à Stripe sans multiplication par 100.

## Application mobile par marque

Une même base de code produit une application par marque. Ajoutez un profil dans `mobile/eas.json` (voir l'exemple `marque-exemple`) avec les variables :

| Variable | Exemple |
|---|---|
| `OPP_APP_NAME` | Sahel Marchés |
| `OPP_BUNDLE_ID` | com.sahelmarches.app |
| `OPP_APP_SLUG`, `OPP_SCHEME` | sahel-marches, sahelmarches |
| `OPP_API_URL` | https://appels.sahel-marches.com |
| `OPP_COLOR_PRIMARY`, `OPP_COLOR_ACCENT`, `OPP_COLOR_INK`, `OPP_COLOR_PAPER` | #7A1F2B… |
| `OPP_LOGO_ACCENT` | Sahel |
| `OPP_EAS_PROJECT_ID` | identifiant du projet Expo de la marque |

Puis `npx eas-cli@latest build --profile <profil>`. Au démarrage, l'application lit `/api/brand` sur le domaine de la marque : un changement de couleurs dans la console s'applique sans republier l'application.

## API publique

`GET /api/brand` renvoie la configuration publique de la marque servie sur le domaine appelé : nom, signature, couleurs, police, arrondi, logo, fonctions actives. Aucun secret n'y figure.

## Sécurité

- Configuration validée par schéma (couleurs hexadécimales, adresses `https://` uniquement, bornes numériques) : une configuration invalide n'est jamais publiée.
- Images ré-encodées par Pillow : seuls les pixels sont conservés. SVG refusé, 2 Mo au plus, servies avec `nosniff` et une CSP fermée.
- Clés Stripe chiffrées (Fernet), jamais réaffichées, jamais exportées ni importées.
- Feuilles de style et images versionnées : le cache des navigateurs est renouvelé à chaque modification.
