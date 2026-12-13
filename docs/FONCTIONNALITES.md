# Ce qui distingue Opportora

Neuf fonctions, ajoutées et testées une à une (décembre 2026). Chacune a sa migration de base de données et ses tests automatisés.

| # | Fonction | Pour l'entreprise | Où |
|---|---|---|---|
| 1 | **Supervision des sources** | Les portails qui changent ou tombent sont repérés et confiés à l'agent de navigation IA | Console › Sources et veille |
| 2 | **Coffre-fort des pièces** | Attestations déposées une fois, reconnues dans chaque check-list, alerte avant expiration | Coffre-fort |
| 3 | **Décision « on y va ou pas »** | Verdict argumenté : éligibilité, délai, chiffre d'affaires, expérience, références, caution, pièces | Fiche de l'appel d'offres |
| 4 | **Assistant WhatsApp** | Liste, fiche, pièces, questions libres et notes vocales, en français, anglais, portugais, arabe | WhatsApp |
| 5 | **Marchés prévus** | Les marchés des plans de passation, des mois avant l'avis | Marchés prévus |
| 6 | **Base des attributions** | Prix de référence et concurrents probables | Attributions ; fiche |
| 7 | **Caution de soumission** | Montant exigé, partenaires, cotation en un clic | Fiche ; Cautions |
| 8 | **Espace de groupement** | Pièces réparties entre partenaires, parts, échanges | Groupements |
| 9 | **Rédaction assistée** | Lettre de soumission, déclarations, pouvoir, offre technique, accord de groupement, en Word | Fiche › Rédiger |

## 1. Supervision des sources et IA

![Console : sources et veille](captures/admin-sources.png)

- Chaque veille enregistre, par source : avis trouvés, erreurs, collectes vides, moteur utilisé.
- Après deux échecs ou deux collectes vides, la source est confiée à l'agent de navigation Browser-Use. Si la lecture simple échoue, l'agent prend aussi le relais immédiatement.
- L'exploitant reçoit un e-mail par jour au plus quand une source échoue trois fois de suite ou reste vide sept jours.
- `OPP_ANALYZER_MODE=auto` (par défaut) choisit l'agent DeerFlow s'il est configuré, sinon le modèle d'IA (`OPP_LLM_API_KEY`), sinon les règles. La console affiche ce qui est réellement actif.

**À faire par l'exploitant :** renseigner `OPP_LLM_API_KEY` (analyse) et `OPENAI_API_KEY` ou une autre clé de modèle (agent de navigation), puis lancer une veille de test depuis la console. Toutes les sources marquées « à vérifier » le seront à cette occasion.

## 2. Coffre-fort des pièces administratives

![Coffre-fort des pièces](captures/coffre-fort.png)

- PDF, JPEG ou PNG (reconnus par leur contenu), 10 Mo au plus, chiffrés en base avec une clé dédiée.
- 16 types de pièces, avec leur validité usuelle (90 jours pour les attestations fiscales et sociales).
- Dans chaque check-list : pièce prête, expirée, expirant avant la date limite, ou absente.
- Rappel par e-mail 15 jours avant l'expiration.

## 3. Décision « on y va ou pas »

![Verdict sur la fiche de l'appel d'offres](captures/decision.png)

- Critères lus dans l'avis, puis dans le dossier d'appel d'offres déposé en PDF (texte natif, ou OCR Tesseract pour les dossiers scannés ; français, anglais, portugais, arabe dans l'image Docker).
- Caution (montant ou pourcentage), chiffre d'affaires minimum, années d'expérience, marchés similaires, visite obligatoire, validité des offres, groupement autorisé, préférence nationale.
- Comparaison avec la capacité déclarée dans le profil (chiffre d'affaires, ancienneté, références, effectif), le coffre-fort, l'éligibilité des étrangers et le délai restant.
- L'IA, si elle est configurée, complète la lecture et signale des points d'attention ; sa sortie est filtrée et typée.

## 4. Assistant WhatsApp

Commandes : `liste`, `fiche 12`, `pièces 12`, `suivre 12`, `coffre`, `aide`. Toute autre question porte sur l'appel d'offres en cours et reçoit une réponse fondée uniquement sur l'avis et le dossier.

**Mise en service :** dans l'application Meta, abonner le webhook `https://<domaine>/api/whatsapp/webhook` (champ `messages`) avec le jeton `OPP_WHATSAPP_VERIFY_TOKEN`, et renseigner `OPP_WHATSAPP_APP_SECRET` : sans lui, tout message est refusé. Les notes vocales demandent `OPP_LLM_API_KEY` (transcription `OPP_TRANSCRIBE_MODEL`, par défaut `whisper-1`).

## 5. Marchés prévus (plans de passation)

![Marchés prévus](captures/marches-prevus.png)

- Import dans la console : CSV, Excel ou PDF ; colonnes reconnues par leur intitulé ; dates au jour, au mois ou au trimestre. Import automatisé : `POST /api/admin/plans`.
- Rapprochement avec le profil des entreprises ; alerte unique pour les marchés prévus dans les 9 mois ; lien automatique avec l'avis quand il paraît.

## 6. Base des résultats d'attribution

![Attributions et prix de référence](captures/attributions.png)

- Collecte quotidienne des contrats attribués par la Banque mondiale en Afrique (`finances.worldbank.org`, jeu « Major Contract Awards ») et des attributions des portails OCDS ; import des avis d'attribution nationaux en CSV ou Excel.
- Recherche, montant médian, fourchette, entreprises qui gagnent le plus, acheteurs les plus actifs.
- Sur chaque fiche : prix de référence et concurrents probables. Formules Pro et Entreprise.

**À vérifier au premier déploiement :** que l'adresse du jeu de données de la Banque mondiale répond depuis le serveur (console › Attributions › Collecter maintenant).

## 7. Caution de soumission

![Demandes de caution](captures/cautions.png)

- Montant lu dans le dossier, ou estimé à 2 % du montant (signalé comme estimation) ; durée = validité des offres + 28 jours.
- Partenaires (banques, assureurs, microfinances, fonds de garantie) déclarés dans la console : pays, montants, taux, frais minimum, délai, commission d'apport, réservation à une marque.
- Le partenaire répond sans compte, par un lien personnel valable 30 jours (jeton stocké sous forme d'empreinte).

## 8. Espace de groupement

![Espace de groupement](captures/groupement.png)

- Une demande de mise en relation acceptée crée le groupement, mené par l'entreprise qui l'a proposée.
- La check-list devient le dossier commun ; le chef de file confie chaque pièce à un membre ; chacun met à jour ses pièces.
- Rôles, parts (100 % au plus), fil d'échanges, offre déposée reportée chez tous les membres.

## 9. Rédaction assistée

![Lettre de soumission](captures/redaction.png)

- Modèles préremplis : lettre de soumission (montant en chiffres et en lettres), déclaration sur l'honneur, pouvoir, trame d'offre technique, accord de groupement.
- Texte modifiable, export Word. La trame d'offre technique peut être rédigée par l'IA, sans invention de références.
- Chaque document rappelle que le modèle du dossier d'appel d'offres prévaut. Faites relire les modèles par un juriste avant l'ouverture commerciale.
