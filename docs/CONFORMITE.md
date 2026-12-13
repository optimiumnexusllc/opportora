# Conformité : données personnelles

Revue faite le 13/12/2026 avec la méthode « compliance-check ». **Ce document n'est pas un avis juridique** : les points marqués « à faire valider » relèvent d'un juriste qualifié dans chaque pays concerné.

## Synthèse

**Ouverture possible, sous conditions.** Le produit applique désormais ce que promet sa politique de confidentialité :
- export des données ;
- suppression du compte ;
- durées de conservation appliquées chaque nuit ;
- cookies strictement nécessaires uniquement.

Restent des démarches administratives et contractuelles, qui ne relèvent pas du code (voir « À faire avant l'ouverture commerciale »).

## Ce qui a été corrigé dans le produit

| Exigence | Avant | Maintenant |
|---|---|---|
| Droit d'accès et de portabilité | Annoncé, mais aucune fonction | Sécurité › Télécharger mes données : fichier JSON de toutes les données de l'entreprise, mot de passe redemandé, action journalisée |
| Limitation de la conservation | « Journaux conservés 12 mois » annoncé, sans purge | Purge chaque nuit (`app/privacy.py`) : journal de sécurité 12 mois, échanges WhatsApp 180 jours, jetons expirés 30 jours, sessions fermées à leur expiration |
| Information des personnes | Texte antérieur aux nouvelles fonctions, en français seulement | Politique réécrite en français et en anglais. Elle couvre : coffre-fort, dossiers et notes vocales envoyés à l'IA, assistant WhatsApp, cautions, groupements, marques blanches, sous-traitants, transferts, durées, cookies, droits, incidents |
| Cookies | Non décrits | Liste des quatre cookies, tous strictement nécessaires : aucun bandeau de consentement requis |
| Minimisation vers l'IA | — | Le fournisseur d'IA ne reçoit ni e-mail, ni mot de passe, ni pièces du coffre-fort (écrit dans la politique, vérifié dans le code) |

## Registre des traitements (article 30 du RGPD)

| Traitement | Personnes | Données | Finalité | Base | Destinataires | Conservation |
|---|---|---|---|---|---|---|
| Comptes et sécurité | Utilisateurs des entreprises clientes | Nom, e-mail, mot de passe haché, 2FA, adresses IP de connexion | Accès au service, sécurité | Contrat ; intérêt légitime (journal) | Hébergeur | Durée du compte ; journal 12 mois |
| Veille et alertes | Idem | Profil de veille, canaux d'alerte | Sélection et envoi des avis | Contrat | E-mail (SMTP), Meta, Telegram, Expo | Durée du compte |
| Coffre-fort | Dirigeants et salariés cités dans les pièces | Pièces administratives (chiffrées) | Préparation des offres | Contrat | Hébergeur | Jusqu'à suppression par le client ou du compte |
| Analyse et rédaction | Idem | Dossiers d'appel d'offres, brouillons, questions, notes vocales | Analyse des critères, rédaction | Contrat | Fournisseur d'IA | Durée du compte ; WhatsApp 180 jours |
| Mise en relation, groupements, cautions | Contacts des entreprises | Nom, e-mail, messages | Partenariats, cautions | Contrat | Entreprises partenaires, banques et assureurs choisis | Durée du compte |
| Paiements | Payeurs | Références de transaction, montant | Facturation | Contrat ; obligation légale | Stripe, CinetPay, Paystack | Durée légale comptable |

## À faire avant l'ouverture commerciale

1. **Accords de traitement (DPA)** avec chaque sous-traitant : hébergeur, fournisseur SMTP, fournisseur d'IA, Meta (WhatsApp Business), Expo, Sentry. Il faut vérifier pour chacun :
   - les clauses contractuelles types pour les données venant de l'Union européenne ;
   - que les données envoyées à l'IA ne servent pas à entraîner ses modèles.
2. **Représentant dans l'Union européenne** (article 27 du RGPD) : OPTIMIUM NEXUS LLC n'est pas établie dans l'UE et vise des clients en zone euro. *À faire valider.*
3. **Formalités nationales** dans les pays où des clients sont servis. *À faire valider pays par pays.* Exemples :
   - Côte d'Ivoire : ARTCI ;
   - Sénégal : CDP ;
   - Nigeria : NDPC ;
   - Kenya : ODPC ;
   - Afrique du Sud : Information Regulator ;
   - Ghana : Data Protection Commission ;
   - Maroc : CNDP.
4. **Contrat avec chaque marque blanche** : qui est responsable de traitement, qui est sous-traitant, comment les demandes des personnes sont traitées, ce qui se passe en fin de contrat.
5. **Procédure en cas de violation de données** (ci-dessous) : la tester une fois par an, en même temps que la restauration d'une sauvegarde.
6. **CGU** : faire relire les clauses de responsabilité, de droit applicable et de consommation pour les pays visés.

## Procédure en cas de violation de données

1. **Contenir** :
   - `opportora revoke-sessions` pour les comptes touchés ;
   - changer les clés exposées (`opportora config set …`) ;
   - si nécessaire, `opportora stop`.
2. **Établir les faits** à partir du journal d'audit (`/admin/audit`) et des journaux du serveur : données, personnes, période, cause.
3. **Notifier** :
   - l'autorité compétente dans les 72 heures après la découverte pour le RGPD, et dans les délais propres à chaque loi nationale ;
   - les personnes concernées sans tarder si le risque est élevé, avec les mesures à prendre.
4. **Corriger, puis consigner** l'incident, les décisions et les preuves dans un registre des violations.
