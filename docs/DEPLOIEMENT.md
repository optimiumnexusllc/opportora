# Déploiement, mise à jour et mise en service — procédure tout-en-un

Toutes les commandes, de la création du serveur à l'exploitation courante. L'installation est entièrement automatisée et testée chaque semaine sur une machine Ubuntu neuve par le workflow GitHub « Installation de bout en bout ».

---

## 1. Avant de commencer (une fois)

| Élément | Exigence |
|---|---|
| Serveur | VPS Ubuntu 24.04 LTS (ou 22.04, Debian 12), 2 vCPU, **4 Go de RAM** (8 Go avec DeerFlow), 60 Go de disque |
| Accès | Votre clé SSH publique ajoutée à la création du serveur |
| Domaine | Deux enregistrements DNS **A** : `opportora.com` et `www.opportora.com` → adresse IP du serveur |

Sans clé SSH, créez-en une sur votre ordinateur :

```bash
ssh-keygen -t ed25519 -C "vous@exemple.com"
ssh-copy-id root@IP_DU_SERVEUR
```

---

## 2. Installation

Connectez-vous au serveur :

```bash
ssh root@IP_DU_SERVEUR
```

### Option A — une seule commande

Le script clone lui-même le dépôt, puis installe tout :

```bash
curl -fsSL https://raw.githubusercontent.com/optimiumnexusllc/opportora/main/install.sh \
  | sudo bash -s -- --domain opportora.com --email vous@exemple.com
```

### Option B — étape par étape, avec le git clone explicite

```bash
sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/optimiumnexusllc/opportora.git /opt/opportora/src
sudo bash /opt/opportora/src/install.sh --domain opportora.com --email vous@exemple.com
```

Sans options, le script pose les deux questions (domaine, e-mail) puis ne demande plus rien.

### Options utiles

| Option | Usage |
|---|---|
| `--admin vous@exemple.com` | Compte administrateur de la plateforme (par défaut : l'e-mail) |
| `--admin-ips "203.0.113.4/32"` | Seules ces adresses ouvrent la console `/admin` |
| `--env-file cles.env` | Reprend vos clés (SMTP, IA, Stripe, WhatsApp…) : mise en service complète en une fois |
| `--auto-update` | Mises à jour automatiques chaque nuit, uniquement des versions validées par la CI |
| `--with-deerflow` | Installe aussi DeerFlow (analyse approfondie des dossiers) |
| `--ref v1.4.0` | Installe une étiquette, une branche ou un commit précis |
| `--image-source build` | Construit l'image sur le serveur au lieu de télécharger celle de GitHub |
| `--check` | Vérifications préalables seulement |
| `--yes` | Aucune question (installation sans surveillance) |
| `--token …` | Seulement si le dépôt devient privé (jeton jamais conservé sur le disque) |

**Mise en service complète en une commande :** préparez `cles.env` (mêmes noms que `.env.example`), copiez-le sur le serveur, puis :

```bash
sudo bash /opt/opportora/src/install.sh --domain opportora.com --email vous@exemple.com \
  --env-file cles.env --auto-update --admin-ips "203.0.113.4/32" --yes
shred -u cles.env
```

### Ce que fait le script, dans l'ordre

1. **Vérifications** : système, architecture, mémoire, disque, ports 80/443, accès à GitHub, DNS du domaine.
2. **Serveur** : mises à jour, correctifs de sécurité automatiques, noyau durci, Docker, mémoire d'échange, compte `deploy`, pare-feu (SSH, HTTP, HTTPS), fail2ban, SSH par clé uniquement.
3. **Code source** : clone dans `/opt/opportora/src`, à la version demandée.
4. **Configuration** : `/opt/opportora/.env` avec les secrets générés (clé de l'application, mots de passe PostgreSQL et Redis, phrase des sauvegardes), droits 600.
5. **Image** : celle publiée par GitHub Actions pour ce commit (testée et analysée), sinon construite sur le serveur.
6. **Démarrage** : PostgreSQL, Redis, application, planificateur, Caddy (HTTPS automatique), migrations, contrôle de santé.
7. **Mise en service** : compte administrateur (mot de passe provisoire dans `/root/opportora-identifiants.txt`), tâches planifiées, DeerFlow si demandé.
8. **Bilan** : `opportora doctor`, récapitulatif dans `/root/opportora-installation.txt`, journal dans `/var/log/opportora/`.

Le script est **idempotent** : relancé, il répare ou reprend une installation interrompue, sans perdre de données.

---

## 3. Juste après l'installation

```bash
opportora config get BACKUP_PASSPHRASE   # à copier dans un gestionnaire de mots de passe, HORS du serveur
sudo cat /root/opportora-identifiants.txt # mot de passe provisoire administrateur
sudo shred -u /root/opportora-identifiants.txt
```

Puis, dans le navigateur :
1. Ouvrez `https://opportora.com/connexion`.
2. Changez le mot de passe et activez la double authentification (menu **Sécurité**).
3. La console `/admin` est alors accessible.

### Clés des services

```bash
opportora config            # ce qui est configuré, ce qui manque
opportora config wizard     # assistant pas à pas : IA, e-mails, Stripe, CinetPay, Paystack, WhatsApp, hébergeur, sauvegardes
opportora config set OPP_LLM_API_KEY sk-…   # une clé précise (redémarrage automatique)
```

### Déploiement continu depuis GitHub (facultatif)

```bash
sudo opportora github
```

La commande crée une clé de déploiement et affiche les trois secrets à créer dans GitHub (`VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`) et la variable `OPP_DOMAIN`, ainsi que les commandes `gh` équivalentes.

---

## 4. Mises à jour

### Trois façons de mettre à jour

| Façon | Commande | Quand |
|---|---|---|
| Manuelle | `opportora update` | Quand vous le décidez |
| Automatique | `sudo opportora auto-update on` | Chaque nuit à 04:15 UTC |
| Continue | `git push` sur `main` | GitHub Actions teste, publie puis déploie |

Chaque mise à jour, quelle que soit la façon :
1. récupère la version (`git fetch`) et vérifie que toutes ses vérifications GitHub ont réussi ;
2. installe les fichiers d'exploitation et ajoute à `.env` les nouveaux réglages, sans toucher aux vôtres ;
3. prend l'image testée par la CI (ou la construit) ;
4. **sauvegarde la base**, applique les migrations, redémarre, contrôle la santé ;
5. **revient seule à la version précédente** si le contrôle échoue.

La mise à jour automatique n'installe que des versions validées par la CI. Elle ne retente jamais une version qui a déjà échoué et prévient l'exploitant par e-mail en cas d'échec.

### Autres commandes

```bash
opportora update --ref v1.5.0     # une version précise
opportora update --force          # redéployer la version courante
opportora rollback                # revenir à la version précédente
```

---

## 5. Exploitation courante

| Besoin | Commande |
|---|---|
| Bilan de santé complet | `opportora doctor` (envoyé chaque matin par e-mail en cas de problème) |
| État, version | `opportora status` · `opportora version` |
| Journaux | `opportora logs web` · `opportora logs scheduler` · `opportora logs caddy` |
| Redémarrer | `opportora restart` |
| Sauvegarder | `opportora backup` (automatique à 03:30 UTC, 14 jours conservés) |
| Lister, restaurer | `opportora backups` · `opportora restore` (la plus récente) · `opportora restore backups/<fichier>` |
| Veille, portails | `opportora veille` · `opportora sources` |
| Comptes | `opportora create-admin <e-mail>` · `reset-2fa <e-mail>` · `revoke-sessions <e-mail>` |
| Console PostgreSQL ou Python | `opportora psql` · `opportora shell` |
| DeerFlow | `opportora deerflow` |
| Désinstaller | `sudo opportora uninstall` (sauvegardes et configuration copiées dans `/root`) |

Copie des sauvegardes hors du serveur :

```bash
curl https://rclone.org/install.sh | sudo bash
sudo -u deploy rclone config
opportora config set RCLONE_REMOTE b2:opportora-sauvegardes
```

---

## 6. Changer de serveur

**Sur l'ancien serveur :**

```bash
opportora backup
```

Puis copiez `backups/<dernier>.enc` et la valeur de `BACKUP_PASSPHRASE`.

**Sur le nouveau serveur :**
1. Installez avec la même phrase des sauvegardes : `--env-file` contenant `BACKUP_PASSPHRASE=…`.
2. Copiez la sauvegarde dans `/opt/opportora/backups/`.
3. Lancez `opportora restore --yes`.
4. Basculez le DNS vers la nouvelle adresse.

---

## 7. Fichiers et emplacements

| Emplacement | Contenu |
|---|---|
| `/opt/opportora/src` | Code source (clone Git) |
| `/opt/opportora/.env` | Secrets et clés (600, compte `deploy`) |
| `/opt/opportora/deploy.conf` | Dépôt, branche suivie, source des images, mises à jour automatiques |
| `/opt/opportora/backups` | Sauvegardes chiffrées |
| `/opt/opportora/.deploy_history` | Historique des versions déployées |
| `/etc/cron.d/opportora` | Tâches planifiées : sauvegarde, bilan de santé, mise à jour automatique |
| `/var/log/opportora` | Journaux d'installation, de sauvegarde, de mise à jour et des bilans |
| `/usr/local/bin/opportora` | Outil de pilotage |
