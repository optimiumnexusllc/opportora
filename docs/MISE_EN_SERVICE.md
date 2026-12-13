# Mise en service d'Opportora — guide pas à pas

Ce guide part de zéro et aboutit à une plateforme en ligne sur `https://opportora.com`, avec déploiement automatique,
application mobile et paiements. Comptez une heure pour les étapes 1 à 6.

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

## 4. Installation tout-en-un
Connectez-vous au serveur (`ssh root@IP`), puis lancez :
```bash
sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/optimiumnexusllc/opportora.git /opt/opportora/src
sudo bash /opt/opportora/src/install.sh --domain opportora.com --email <votre e-mail> --auto-update
```

Équivalent en une ligne :
```bash
curl -fsSL https://raw.githubusercontent.com/optimiumnexusllc/opportora/main/install.sh | sudo bash -s -- --domain opportora.com --email <votre e-mail> --auto-update
```

Le détail des options et des étapes est dans [DEPLOIEMENT.md](DEPLOIEMENT.md).

À la fin, **copiez hors du serveur**, dans un gestionnaire de mots de passe :
- la phrase de chiffrement des sauvegardes : `opportora config get BACKUP_PASSPHRASE` ;
- le mot de passe provisoire administrateur : `sudo cat /root/opportora-identifiants.txt`. Supprimez ensuite ce fichier.

## 5. Premier accès
1. Ouvrez `https://opportora.com`. Le certificat HTTPS est obtenu en une à deux minutes, une fois le DNS propagé.
2. Connectez-vous avec l'e-mail administrateur et le mot de passe provisoire.
3. Allez dans **Sécurité** : changez le mot de passe, puis activez la double authentification.
4. La console **/admin** est alors accessible.

## 6. Clés des services
```bash
opportora config          # état : ce qui est configuré, ce qui manque
opportora config wizard   # assistant pas à pas
```

| Service | Variables | Où l'obtenir |
|---|---|---|
| Analyse IA | `OPP_LLM_API_KEY`, `OPP_LLM_MODEL` | Fournisseur compatible OpenAI |
| Agent de navigation | `OPENAI_API_KEY` (ou autre modèle via `OPP_BROWSER_USE_LLM`) | Idem |
| E-mails | `OPP_SMTP_*` | Brevo, Amazon SES, Postmark… Configurez SPF, DKIM et DMARC sur opportora.com |
| Paiement en USD et EUR (carte, prélèvement SEPA, portefeuilles) | `OPP_STRIPE_SECRET_KEY`, `OPP_STRIPE_WEBHOOK_SECRET` | Stripe d'OPTIMIUM NEXUS LLC. Clé **restreinte** (`rk_live_…`) avec la seule permission « Checkout Sessions : écriture ». Webhook : `https://opportora.com/api/billing/stripe/webhook`, événements `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed` et `checkout.session.expired` |
| Mobile Money | `OPP_CINETPAY_*`, `OPP_PAYSTACK_SECRET_KEY` | Demandent en général une société enregistrée dans le pays |
| WhatsApp | `OPP_WHATSAPP_TOKEN`, `OPP_WHATSAPP_PHONE_ID`, `OPP_WHATSAPP_VERIFY_TOKEN`, `OPP_WHATSAPP_APP_SECRET` | Meta WhatsApp Cloud API ; webhook `https://opportora.com/api/whatsapp/webhook` |
| Mentions légales | `OPP_HOSTING_PROVIDER` | Nom et adresse de votre hébergeur |

Pour les paiements en euros, activez un solde EUR dans Stripe → Paramètres → Règlement, et ajoutez un compte bancaire en euros.

## 7. Mises à jour
- **Automatiques :** `sudo opportora auto-update on`, déjà actif si vous avez installé avec `--auto-update`. Chaque nuit, la dernière version validée par la CI est installée.
- **À la demande :** `opportora update`.

Dans les deux cas : sauvegarde, migrations, contrôle de santé, et retour automatique en arrière en cas d'échec.

## 8. Déploiement continu (GitHub, facultatif)
```bash
sudo opportora github
```
La commande affiche les secrets à créer dans GitHub (`VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`) et la variable `OPP_DOMAIN`.

Protégez ensuite `main` : **Settings → Branches**, en exigeant les contrôles « CI » et « Sécurité ». Chaque modification fusionnée est alors testée, publiée et déployée, avec retour arrière automatique.

## 9. DeerFlow (analyse approfondie des dossiers, facultatif)
```bash
opportora deerflow
```
Suivez les étapes affichées : tunnel SSH, création du jeton, puis `opportora config set OPP_DEERFLOW_TOKEN …`.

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

## 12. Fonctions avancées
| Fonction | À configurer |
|---|---|
| Analyse par l'IA, lecture des dossiers, réponses de l'assistant, rédaction | `OPP_LLM_API_KEY` (et `OPP_LLM_MODEL`) ; `OPP_ANALYZER_MODE=auto` |
| Agent de navigation (portails complexes, relais des sources en panne) | `OPENAI_API_KEY` ou autre clé de modèle |
| Assistant WhatsApp | `OPP_WHATSAPP_TOKEN`, `OPP_WHATSAPP_PHONE_ID`, `OPP_WHATSAPP_VERIFY_TOKEN`, `OPP_WHATSAPP_APP_SECRET` ; webhook `https://<domaine>/api/whatsapp/webhook` |
| Cautions de soumission | Console › Cautions : déclarer les banques et assureurs partenaires |
| Marchés prévus | Console › Plans de passation : importer les plans publiés par les autorités contractantes |
| Attributions | Automatique (Banque mondiale, OCDS) ; Console › Attributions pour les avis nationaux |

L'OCR des dossiers scannés est inclus dans l'image Docker (Tesseract). Détails : [FONCTIONNALITES.md](FONCTIONNALITES.md).

## 13. Marques blanches (facultatif)
1. Console **Administration › Marques** : créez la marque du partenaire, réglez son thème, ses textes, ses tarifs et ses mentions légales.
2. Onglet **Domaines** : ajoutez son domaine, faites créer chez son registraire le CNAME vers votre domaine et l'enregistrement TXT affiché, puis cliquez sur **Vérifier**. Le certificat HTTPS est émis à la première visite.
3. Onglet **Administrateurs** : confiez la marque au compte du partenaire (double authentification obligatoire).
4. Pour une application mobile à son nom, ajoutez un profil dans `mobile/eas.json` (exemple : `marque-exemple`).

Tout est détaillé dans [MARQUE_BLANCHE.md](MARQUE_BLANCHE.md).

## 14. Juridique et conformité (avant l'ouverture commerciale)
- [ ] Faire relire les CGU, la politique de confidentialité et les mentions légales par un juriste (`app/templates/legal.html`).
- [ ] Recherche d'antériorité puis dépôt de la marque **Opportora** : OAPI (17 pays africains), et OMPI (Madrid) pour l'international.
- [ ] Déclaration du traitement de données auprès des autorités des pays visés (ARTCI en Côte d'Ivoire, CDP au Sénégal…).
- [ ] Fiscalité américaine de la LLC : formulaires 5472 et 1120 chaque année, avec un comptable habitué aux non-résidents.
- [ ] TVA européenne pour les clients particuliers de l'UE (guichet unique non-UE, proposé par Stripe Tax).
- [ ] Vérifier les conditions d'utilisation de chaque portail surveillé.
- [ ] Test d'intrusion externe.
- [ ] Contrat de marque blanche type (licence, reversement, responsabilité des données, mentions légales du partenaire).

## 15. Exploitation au quotidien
Toutes les commandes : [DEPLOIEMENT.md § 5](DEPLOIEMENT.md#5-exploitation-courante).

Chaque matin, `opportora doctor` vérifie les services, le HTTPS, le DNS, le disque, les sauvegardes, la veille et l'IA. Il vous écrit si quelque chose ne va pas.

Testez une **restauration** une fois par trimestre sur un serveur de test : une sauvegarde qu'on n'a jamais restaurée n'est pas une sauvegarde.
