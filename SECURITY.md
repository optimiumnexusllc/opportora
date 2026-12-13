# Sécurité de Opportora

## Signaler une faille
Écrivez à **security@opportora.com** (sans ouvrir de ticket public). Accusé de réception sous 72 heures.

## Mesures en place

| Couche | Mesures |
|---|---|
| Comptes | Mots de passe PBKDF2-SHA256 (600 000 itérations, ré-hachage automatique), 10 caractères minimum, mots de passe courants refusés ; verrouillage temporaire après 5 échecs ; double authentification TOTP à usage unique, limitée par adresse IP et par compte (obligatoire pour la console d'administration en production) ; aucun droit d'administration par l'inscription (création sur le serveur seulement) ; réinitialisation par lien à usage unique (30 min) sans révéler l'existence d'un compte ; « déconnexion partout » |
| Sessions web | Cookie `__Host-` HttpOnly, Secure, SameSite=Lax, 12 h ; jeton signé avec version (révocation instantanée) ; protection CSRF (double soumission, cookie `__Host-`) sur tous les formulaires, déconnexion comprise ; la déconnexion révoque la session côté serveur |
| API mobile | Jeton d'accès de 15 min ; jeton de rafraîchissement opaque (seule son empreinte est stockée), rotation à chaque usage, détection de réutilisation (révocation de toute la famille) ; stockage dans le Keychain / Keystore |
| Application | Limitation de débit (Redis) : connexion, inscription, 2FA, réinitialisation ; en-têtes CSP stricte, HSTS preload, X-Frame-Options, Permissions-Policy, COOP/CORP ; secrets 2FA chiffrés (Fernet) ; documentation d'API désactivée en production ; isolation stricte des données par entreprise ; webhooks de paiement signés **et** revérifiés auprès du prestataire |
| Administration | Console invisible (404) pour les non-administrateurs, filtrable par IP (`ADMIN_ALLOW_IPS`), 2FA obligatoire ; journal d'audit de toutes les actions sensibles |
| Marque blanche | Configuration validée par schéma avant publication ; images ré-encodées (SVG refusé, 2 Mo maximum, `nosniff`, CSP fermée) ; clés Stripe des marques chiffrées, jamais réaffichées ni exportées ; administrateurs de marque cloisonnés à leur marque (404 ailleurs), sans accès aux réglages de la plateforme, ne nommant que des utilisateurs de leur marque ; adresse d'expéditeur limitée aux domaines vérifiés de la marque ; paiements Stripe validés seulement par le compte qui les a encaissés, au bon montant ; aperçu réservé aux administrateurs ; certificat HTTPS émis uniquement pour un domaine vérifié par DNS ; route `/internal` jamais exposée |
| Données des entreprises | Coffre-fort chiffré (clé dédiée), fichiers reconnus par leur contenu et servis en téléchargement avec `nosniff` ; dossiers PDF analysés côté serveur, jamais exécutés ; cloisonnement strict par entreprise (coffre-fort, dossiers, groupements, cautions, brouillons), suppression avec le compte |
| Intégrations | Webhook WhatsApp refusé sans signature HMAC valide, messages dédoublonnés et limités par numéro ; liens des partenaires de caution à usage personnel (jeton aléatoire stocké en empreinte, 30 jours) ; textes envoyés à l'IA encadrés comme données (consigne de ne suivre aucune instruction qu'ils contiennent), sorties de l'IA filtrées et typées ; collecteurs limités aux adresses publiques à chaque redirection (pas de requête forcée vers le réseau interne), réponses plafonnées ; TLS du serveur SMTP vérifié ; adresse d'alerte unique et validée, numéro WhatsApp unique par entreprise |
| Conteneurs | Utilisateur non-root, `no-new-privileges`, toutes capacités Linux retirées (ajouts minimaux), système de fichiers en lecture seule pour l'application, limites mémoire et processus ; base et Redis sur un réseau interne sans accès Internet ni port publié |
| Serveur | Pare-feu (22/80/443), SSH par clé uniquement, fail2ban (sshd + récidive), mises à jour de sécurité automatiques, durcissement du noyau (sysctl), auditd |
| Données | Sauvegardes quotidiennes chiffrées AES-256 (clé hors serveur), empreinte SHA-256, rétention 14 jours, copie externe possible (rclone) |
| Chaîne logicielle | CI : tests, lint, Bandit, pip-audit, gitleaks, CodeQL (Python et TypeScript), Trivy (image et configuration) ; image bloquée si faille critique ; Dependabot (actions, pip, npm, Docker) ; dépendances Python verrouillées avec empreintes SHA-256 (`requirements.lock`, installées avec `--require-hashes`) ; versions épinglées (Browser-Use, DeerFlow, eas-cli) ; installation complète testée chaque semaine sur un serveur neuf |

## Audit et modèle de menaces
- Dernier audit complet, constats et corrections : [docs/AUDIT_SECURITE.md](docs/AUDIT_SECURITE.md) (13/12/2026).
- Modèle de menaces STRIDE et LINDDUN : [docs/MODELE_MENACES.md](docs/MODELE_MENACES.md).

## Points à traiter par l'exploitant
- Garder `BACKUP_PASSPHRASE` dans un gestionnaire de mots de passe, hors du serveur.
- Restreindre `ADMIN_ALLOW_IPS` aux adresses de l'équipe.
- Activer la 2FA sur GitHub, le registraire du domaine, Stripe, CinetPay, Paystack, Expo et l'hébergeur.
- Faire réaliser un test d'intrusion externe avant l'ouverture commerciale.
