# Mise en service d'Opportora — guide pas à pas

Ce guide part de zéro et aboutit à une plateforme en ligne sur `https://opportora.com`, avec déploiement automatique,
application mobile et paiements. Comptez une demi-journée pour les étapes 1 à 7.

---

## 1. Domaine
1. Réservez **opportora.com** chez un registraire sérieux (Cloudflare, Gandi, OVHcloud, Namecheap…).
   Activez la double authentification et le verrouillage contre le transfert.
2. Réservez aussi, par protection : **opportoria.com**, et si possible `opportora.africa` et `opportora.ci`.

## 2. Serveur (VPS)
- **Système :** Ubuntu 24.04 LTS.
- **Mémoire :** **4 Go de RAM minimum** ; 8 Go si DeerFlow tourne sur le même serveur.
- **Disque :** 2 vCPU et 60 Go SSD.
- **Emplacement :** un centre de données proche de vos clients, par exemple en Europe de l'Ouest ou à Johannesburg.
- **Accès :** à la création, ajoutez votre **clé SSH publique**. Si vous n'en avez pas, créez-la sur votre ordinateur avec `ssh-keygen -t ed25519`.
- **Après la création :** notez l'adresse IP du serveur.

## 3. DNS
Chez le registraire, créez deux enregistrements A, chacun vers l'IP du serveur :
- `opportora.com` ;
- `www.opportora.com`.

## 4. Jeton de lecture GitHub (dépôt privé)
GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate :
- Repository access : `optimiumnexusllc/opportora` uniquement
- Permissions : **Contents : Read-only** · Expiration : 30 jours

Le script ne garde pas ce jeton sur le disque après l'installation.

## 5. Installation tout-en-un
Connectez-vous au serveur (`ssh root@IP`), puis :
```bash
curl -fsSL -H "Authorization: Bearer <JETON>" \
  https://raw.githubusercontent.com/optimiumnexusllc/opportora/main/install.sh -o install.sh
sudo bash install.sh --domain opportora.com --email <votre e-mail> \
  --repo optimiumnexusllc/opportora --token <JETON> --admin-ips "<votre IP publique>/32"
```

Le script ne demande rien pendant l'exécution.

À la fin, **copiez en lieu sûr, hors du serveur**, dans un gestionnaire de mots de passe :
- la **phrase de chiffrement des sauvegardes** (`BACKUP_PASSPHRASE`) ;
- la **clé privée de déploiement** affichée, pour GitHub ;
- le **mot de passe provisoire administrateur**.

> Votre IP change souvent ? Laissez `--admin-ips` de côté : la console reste protégée par mot de passe
> et double authentification. Vous pourrez restreindre plus tard dans `/opt/opportora/.env` (`ADMIN_ALLOW_IPS`).

## 6. Premier accès
1. Ouvrez `https://opportora.com`. Le certificat HTTPS est obtenu automatiquement en une à deux minutes, une fois le DNS propagé.
2. Connectez-vous avec l'e-mail administrateur et le mot de passe provisoire.
3. Allez dans **Sécurité** et faites deux choses :
   - **changez le mot de passe** ;
   - **activez la double authentification** (Google Authenticator, Microsoft Authenticator ou Aegis).
4. La console **/admin** est alors accessible.

## 7. Clés des services (`/opt/opportora/.env`)
Éditez le fichier avec `sudo -u deploy nano /opt/opportora/.env`, puis appliquez avec `opportora restart`.

| Service | Variables | Où l'obtenir |
|---|---|---|
| Analyse IA (au choix) | `OPP_ANALYZER_MODE=llm`, `OPP_LLM_API_KEY`, `OPP_LLM_MODEL` | Fournisseur LLM compatible OpenAI |
| Navigation agentique | `OPENAI_API_KEY` (ou autre modèle via `OPP_BROWSER_USE_LLM`) | Idem |
| E-mails | `OPP_SMTP_*` | Brevo, Amazon SES, Postmark… Configurez SPF, DKIM et DMARC sur opportora.com |
| Paiement par carte en USD et EUR | `OPP_STRIPE_SECRET_KEY`, `OPP_STRIPE_WEBHOOK_SECRET` | Compte Stripe d'OPTIMIUM NEXUS LLC. Webhook : `https://opportora.com/api/billing/stripe/webhook`, événement `checkout.session.completed` |
| Mobile Money (plus tard) | `OPP_CINETPAY_*`, `OPP_PAYSTACK_SECRET_KEY` | Demandent en général une société enregistrée dans le pays (voir § 11) |
| WhatsApp | `OPP_WHATSAPP_TOKEN`, `OPP_WHATSAPP_PHONE_ID` | Meta WhatsApp Cloud API, avec un modèle de message approuvé |
| Mentions légales | `OPP_HOSTING_PROVIDER` | Nom et adresse de votre hébergeur |

Pour les paiements en euros, activez un solde EUR dans Stripe → Paramètres → Règlement, et ajoutez un compte bancaire en euros.
Sans cela, Stripe convertit les euros en dollars.

## 8. Déploiement continu (GitHub)
Dans le dépôt → **Settings → Secrets and variables → Actions** :
- **Secrets** :
  - `VPS_HOST` (IP du serveur) ;
  - `VPS_USER` = `deploy` ;
  - `VPS_SSH_KEY` (la clé privée affichée à l'étape 5).
- **Variables** : `OPP_DOMAIN` = `opportora.com`.

Puis **Settings → Branches** : protégez `main` en exigeant que les contrôles « CI » et « Sécurité » passent avant fusion.
Ensuite, chaque modification fusionnée dans `main` est testée, analysée, construite et déployée. En cas d'échec du contrôle de santé, la version précédente est restaurée automatiquement.

## 9. DeerFlow (analyse approfondie des dossiers, facultatif)
```bash
sudo -u deploy /opt/opportora/scripts/install_deerflow.sh
```
Suivez les trois étapes affichées : tunnel SSH, création du jeton DeerFlow, puis `OPP_ANALYZER_MODE=deerflow`.

## 10. Portails d'appels d'offres
```bash
opportora sources          # teste chaque portail : joignable ? combien d'avis ?
opportora veille bceao     # lance une veille sur une source
```
- **Sources « à vérifier » :** corrigez les adresses dans `app/sources.yaml` et ajoutez des sélecteurs CSS si besoin. Faites-le par une modification du dépôt : elle sera relue, testée et déployée automatiquement.
- **Suivi :** le workflow « Santé des portails » refait ce contrôle chaque lundi.

## 11. Application mobile (Android et iOS)
1. Créez un compte sur expo.dev (société OPTIMIUM NEXUS LLC), puis dans `mobile/` lancez :
   `npx eas-cli@latest login` puis `npx eas-cli@latest init`. Cela renseigne `projectId`, indispensable aux notifications push.
2. Remplacez les icônes de `mobile/assets/` par celles d'Opportora (1024 × 1024 px).
3. Ouvrez les comptes **Google Play Console** et **Apple Developer** au nom de la société.
   Apple exige un numéro D-U-N-S, gratuit, à demander pour OPTIMIUM NEXUS LLC.
4. Ajoutez le secret GitHub `EXPO_TOKEN` : les builds se lancent à chaque modification de `mobile/`.
5. **Publication :** `npx eas-cli@latest submit -p android` puis `-p ios`.
   - Politique de confidentialité à indiquer : `https://opportora.com/confidentialite`.
   - Suppression de compte : depuis la page Sécurité du site.

## 10 bis. Fonctions avancées
| Fonction | À configurer |
|---|---|
| Analyse par l'IA, lecture des dossiers, réponses de l'assistant, rédaction | `OPP_LLM_API_KEY` (et `OPP_LLM_MODEL`) ; `OPP_ANALYZER_MODE=auto` |
| Agent de navigation (portails complexes, relais des sources en panne) | `OPENAI_API_KEY` ou autre clé de modèle |
| Assistant WhatsApp | `OPP_WHATSAPP_TOKEN`, `OPP_WHATSAPP_PHONE_ID`, `OPP_WHATSAPP_VERIFY_TOKEN`, `OPP_WHATSAPP_APP_SECRET` ; webhook `https://<domaine>/api/whatsapp/webhook` |
| Cautions de soumission | Console › Cautions : déclarer les banques et assureurs partenaires |
| Marchés prévus | Console › Plans de passation : importer les plans publiés par les autorités contractantes |
| Attributions | Automatique (Banque mondiale, OCDS) ; Console › Attributions pour les avis nationaux |

L'OCR des dossiers scannés est inclus dans l'image Docker (Tesseract). Détails : [FONCTIONNALITES.md](FONCTIONNALITES.md).

## 11 bis. Marques blanches (facultatif)
1. Console **Administration › Marques** : créez la marque du partenaire, réglez son thème, ses textes, ses tarifs et ses mentions légales.
2. Onglet **Domaines** : ajoutez son domaine, faites créer chez son registraire le CNAME vers votre domaine et l'enregistrement TXT affiché, puis cliquez sur **Vérifier**. Le certificat HTTPS est émis à la première visite.
3. Onglet **Administrateurs** : confiez la marque au compte du partenaire (double authentification obligatoire).
4. Pour une application mobile à son nom, ajoutez un profil dans `mobile/eas.json` (exemple : `marque-exemple`).

Tout est détaillé dans [MARQUE_BLANCHE.md](MARQUE_BLANCHE.md).

## 12. Juridique et conformité (avant l'ouverture commerciale)
- [ ] Faire relire les CGU, la politique de confidentialité et les mentions légales par un juriste (`app/templates/legal.html`).
- [ ] Recherche d'antériorité puis dépôt de la marque **Opportora** : OAPI (17 pays africains), et OMPI (Madrid) pour l'international.
- [ ] Déclaration du traitement de données auprès des autorités des pays visés (ARTCI en Côte d'Ivoire, CDP au Sénégal…).
- [ ] Fiscalité américaine de la LLC : formulaires 5472 et 1120 chaque année, avec un comptable habitué aux non-résidents.
- [ ] TVA européenne pour les clients particuliers de l'UE (guichet unique non-UE, proposé par Stripe Tax).
- [ ] Vérifier les conditions d'utilisation de chaque portail surveillé.
- [ ] Test d'intrusion externe.
- [ ] Contrat de marque blanche type (licence, reversement, responsabilité des données, mentions légales du partenaire).

## 13. Exploitation au quotidien
| Besoin | Commande (sur le serveur) |
|---|---|
| État et version | `opportora status` |
| Journaux | `opportora logs web` · `opportora logs scheduler` |
| Sauvegarde immédiate | `opportora backup` (automatique chaque nuit à 03:30 UTC) |
| Restauration | `opportora restore backups/<fichier>.sql.gz.enc` |
| Revenir à la version précédente | `opportora rollback` |
| Gérer un compte | `opportora create-admin <e-mail>` · `opportora reset-2fa <e-mail>` · `opportora revoke-sessions <e-mail>` |

Testez une **restauration** une fois par trimestre sur un serveur de test : une sauvegarde qu'on n'a jamais restaurée n'est pas une sauvegarde.
