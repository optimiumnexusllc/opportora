# Référencement (SEO)

Audit fait sur le code le 13/12/2026, avant la mise en ligne. Les volumes de recherche et les positions seront mesurés une fois le site publié (Google Search Console, Bing Webmaster Tools).

## En place

| Contrôle | État |
|---|---|
| Titre et description par page, propres à chaque marque | Oui (console › Référencement) |
| Langues | Une adresse par langue : français sans paramètre, anglais avec `?lang=en`. Adresse canonique et `hreflang` (dont `x-default`) sur chaque page |
| Aperçus de partage (WhatsApp, LinkedIn, Facebook, X) | Open Graph complet et carte `summary_large_image`. Image 1200×630 par défaut (`/static/og.png`) ; une marque peut téléverser la sienne |
| Données structurées | `Organization`, `WebSite` et `SoftwareApplication` avec les offres en FCFA, EUR et USD (page d'accueil) |
| `robots.txt` | Espaces privés, API, liens de caution, réinitialisation et connexion exclus. Plan du site déclaré |
| Plan du site | Pages publiques, variantes de langue, date de mise à jour. Un plan par marque, sur son propre domaine |
| Pages d'erreur | Code HTTP exact et `noindex` |
| Mobile, accessibilité, HTTPS | Mise en page adaptée (testée à 390 px), WCAG 2.2 AA, HTTPS obligatoire avec HSTS |
| Performance | Pas de script bloquant, police préchargée, fichiers statiques mis en cache 7 jours, compression zstd ou gzip |

## Après la mise en ligne

1. Déclarer `https://opportora.com` dans Google Search Console et Bing Webmaster Tools, puis soumettre `/sitemap.xml`.
2. Vérifier l'aperçu d'un lien partagé dans WhatsApp et LinkedIn (Post Inspector).
3. Valider les données structurées avec le test des résultats enrichis de Google.
4. Pour chaque marque blanche : remplir l'onglet Référencement (titre, description), téléverser une image de partage, et déclarer son domaine dans Search Console.

## Pistes de contenu (à valider avec les données de recherche)

Les recherches visées sont surtout longues et précises, avec une intention forte : une entreprise qui cherche des marchés dans un pays ou un secteur.

| Piste | Format | Pourquoi |
|---|---|---|
| « Appels d'offres en Côte d'Ivoire », « au Sénégal »… (un par pays couvert) | Page par pays : portails officiels, règles locales, derniers avis anonymisés, inscription | Intention forte, peu de pages de qualité en français |
| « Appels d'offres Banque mondiale / BAD en Afrique » | Page par bailleur | Recherches des bureaux d'études et des entreprises étrangères |
| Glossaire : DAO, AAO, DRP, AMI, caution de soumission, RCCM, attestation de régularité fiscale, BPU, DQE | Glossaire avec une ancre par terme | Questions fréquentes des PME. Contenu durable qui attire des liens |
| Guides : « Comment répondre à un appel d'offres public en zone UEMOA », « Constituer un groupement » | Guide long | Étape de réflexion ; mène vers la décision « on y va ou pas » et la rédaction assistée |
| Version anglaise pour les entreprises étrangères (« tenders in Africa », « African public procurement ») | Mêmes pages en anglais | Cible internationale, facturation en EUR et USD |
