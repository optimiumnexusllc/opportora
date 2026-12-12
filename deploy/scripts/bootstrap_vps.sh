#!/usr/bin/env bash
# =============================================================================
#  SikaTenders — préparation d'un VPS neuf (Ubuntu 22.04 / 24.04 ou Debian 12)
#  À lancer UNE fois, en root :
#    curl -fsSL https://raw.githubusercontent.com/<compte>/<depot>/main/deploy/scripts/bootstrap_vps.sh -o bootstrap.sh
#    sudo bash bootstrap.sh --domain sikatenders.com --email vous@exemple.com --repo <compte>/<depot>
#  Le script est idempotent : on peut le relancer sans risque.
# =============================================================================
set -euo pipefail

DOMAIN="" EMAIL="" REPO="" SRC="" ADMIN_IPS="0.0.0.0/0 ::/0" APP_DIR=/opt/sikatenders DEPLOY_USER=deploy HARDEN_SSH=1
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN=$2; shift 2 ;;
    --email) EMAIL=$2; shift 2 ;;
    --repo) REPO=$2; shift 2 ;;
    --src) SRC=$2; shift 2 ;;
    --admin-ips) ADMIN_IPS=$2; shift 2 ;;
    --no-ssh-hardening) HARDEN_SSH=0; shift ;;
    *) echo "Option inconnue : $1"; exit 1 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "À lancer en root (sudo)."; exit 1; }
[ -n "$DOMAIN" ] && [ -n "$EMAIL" ] || { echo "Usage : $0 --domain sikatenders.com --email vous@exemple.com [--repo compte/depot]"; exit 1; }
say() { printf '\n\033[1;33m▶ %s\033[0m\n' "$*"; }

say "Mises à jour système et paquets de base"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q && apt-get upgrade -yq
apt-get install -yq ca-certificates curl git ufw fail2ban unattended-upgrades jq openssl cron auditd needrestart dnsutils
dpkg-reconfigure -fnoninteractive unattended-upgrades
timedatectl set-timezone UTC || true

say "Durcissement du noyau (sysctl)"
cat > /etc/sysctl.d/90-sikatenders.conf <<'SYS'
net.ipv4.tcp_syncookies = 1
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.default.accept_redirects = 0
net.ipv6.conf.all.accept_redirects = 0
net.ipv4.conf.all.send_redirects = 0
net.ipv4.conf.all.accept_source_route = 0
net.ipv4.conf.all.log_martians = 1
net.ipv4.icmp_echo_ignore_broadcasts = 1
kernel.kptr_restrict = 2
kernel.dmesg_restrict = 1
kernel.unprivileged_bpf_disabled = 1
fs.protected_hardlinks = 1
fs.protected_symlinks = 1
SYS
sysctl --system >/dev/null
systemctl enable --now auditd >/dev/null 2>&1 || true

say "Docker"
if ! command -v docker >/dev/null; then curl -fsSL https://get.docker.com | sh; fi
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "5" }, "live-restore": true,
  "no-new-privileges": true, "userland-proxy": false }
JSON
systemctl enable --now docker && systemctl restart docker

say "Mémoire d'échange (Chromium + PostgreSQL sur petits VPS)"
if ! swapon --show | grep -q .; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -w vm.swappiness=10 && echo 'vm.swappiness=10' > /etc/sysctl.d/99-swap.conf
fi

say "Utilisateur de déploiement « $DEPLOY_USER »"
id "$DEPLOY_USER" >/dev/null 2>&1 || adduser --disabled-password --gecos "" "$DEPLOY_USER"
usermod -aG docker "$DEPLOY_USER"
install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" /home/$DEPLOY_USER/.ssh
touch /home/$DEPLOY_USER/.ssh/authorized_keys
[ -f /root/.ssh/authorized_keys ] && cat /root/.ssh/authorized_keys >> /home/$DEPLOY_USER/.ssh/authorized_keys
KEY=/home/$DEPLOY_USER/.ssh/github_actions
if [ ! -f "$KEY" ]; then
  ssh-keygen -t ed25519 -N "" -C "github-actions@$DOMAIN" -f "$KEY" -q
  cat "$KEY.pub" >> /home/$DEPLOY_USER/.ssh/authorized_keys
  NEW_KEY=1
fi
sort -u -o /home/$DEPLOY_USER/.ssh/authorized_keys /home/$DEPLOY_USER/.ssh/authorized_keys
chown -R "$DEPLOY_USER:$DEPLOY_USER" /home/$DEPLOY_USER/.ssh && chmod 600 /home/$DEPLOY_USER/.ssh/*

say "Pare-feu (SSH, HTTP, HTTPS) et fail2ban"
ufw default deny incoming && ufw default allow outgoing
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp
ufw --force enable
cat > /etc/fail2ban/jail.d/sikatenders.local <<'F2B'
[sshd]
enabled = true
maxretry = 4
bantime = 1h
[recidive]
enabled = true
bantime = 1w
findtime = 1d
F2B
systemctl enable --now fail2ban && systemctl restart fail2ban

if [ "$HARDEN_SSH" = 1 ] && [ -s /root/.ssh/authorized_keys ]; then
  say "Durcissement SSH (connexion par clé uniquement)"
  cat > /etc/ssh/sshd_config.d/99-sikatenders.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
MaxAuthTries 3
LoginGraceTime 30
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding local
ClientAliveInterval 300
ClientAliveCountMax 2
CONF
  systemctl reload ssh 2>/dev/null || systemctl reload sshd
else
  echo "⚠  Pas de clé SSH root trouvée : connexion par mot de passe laissée active. Ajoutez une clé puis relancez."
fi

say "Dossier de l'application $APP_DIR"
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$APP_DIR" "$APP_DIR/backups" "$APP_DIR/scripts"
FILES="docker-compose.prod.yml Caddyfile scripts/deploy.sh scripts/backup.sh scripts/restore.sh scripts/install_deerflow.sh scripts/sikactl"
if [ -n "$SRC" ]; then
  for f in $FILES; do cp "$SRC/deploy/$f" "$APP_DIR/$f"; done
  cp "$SRC/.env.example" /tmp/env.example
elif [ -n "$REPO" ]; then
  for f in $FILES; do
    curl -fsSL "https://raw.githubusercontent.com/$REPO/main/deploy/$f" -o "$APP_DIR/$f" || echo "  (non récupéré : $f — le premier déploiement GitHub l'enverra)"
  done
  curl -fsSL "https://raw.githubusercontent.com/$REPO/main/.env.example" -o /tmp/env.example || true
fi
[ -f "$APP_DIR/scripts/sikactl" ] && chmod 755 "$APP_DIR/scripts/sikactl" && ln -sf "$APP_DIR/scripts/sikactl" /usr/local/bin/sikactl
if [ ! -f "$APP_DIR/.env" ]; then
  gen() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
  { [ -f /tmp/env.example ] && cat /tmp/env.example; } > "$APP_DIR/.env" || true
  touch "$APP_DIR/.env"
  set_kv() { grep -q "^$1=" "$APP_DIR/.env" && sed -i "s|^$1=.*|$1=$2|" "$APP_DIR/.env" || echo "$1=$2" >> "$APP_DIR/.env"; }
  set_kv SIKA_DOMAIN "$DOMAIN"
  set_kv ACME_EMAIL "$EMAIL"
  set_kv SIKA_BASE_URL "https://$DOMAIN"
  set_kv SIKA_ADMIN_EMAIL "$EMAIL"
  set_kv SIKA_SECRET_KEY "$(gen 64)"
  set_kv POSTGRES_PASSWORD "$(gen 32)"
  set_kv REDIS_PASSWORD "$(gen 32)"
  set_kv BACKUP_PASSPHRASE "$(gen 48)"
  set_kv ADMIN_ALLOW_IPS "$ADMIN_IPS"
  chmod 600 "$APP_DIR/.env"
  NEW_ENV=1
fi
chown -R "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"
chmod +x "$APP_DIR"/scripts/*.sh 2>/dev/null || true

say "Sauvegarde quotidienne de la base (03:30 UTC, 14 jours conservés)"
echo "30 3 * * * $DEPLOY_USER cd $APP_DIR && ./scripts/backup.sh >> $APP_DIR/backups/backup.log 2>&1" > /etc/cron.d/sikatenders-backup

say "Terminé ✔"
IP=$(curl -fsS https://api.ipify.org || hostname -I | awk '{print $1}')
cat <<MSG

Étapes suivantes :
 1. DNS : créez deux enregistrements A  →  $DOMAIN  et  www.$DOMAIN  vers  $IP
 2. Complétez les clés dans $APP_DIR/.env  (LLM, SMTP, CinetPay, Paystack, Stripe, WhatsApp…)
 3. Dans GitHub → Settings → Secrets and variables → Actions, ajoutez :
      VPS_HOST = $IP
      VPS_USER = $DEPLOY_USER
      VPS_SSH_KEY = (la clé privée ci-dessous)
 4. (Facultatif) DeerFlow : sudo -u $DEPLOY_USER $APP_DIR/scripts/install_deerflow.sh
 5. Poussez sur la branche main : GitHub Actions teste, construit et déploie.
MSG
if [ "${NEW_ENV:-0}" = 1 ]; then
  echo; echo "⚠  Copiez la phrase de chiffrement des sauvegardes dans un gestionnaire de mots de passe, HORS du serveur :"
  grep '^BACKUP_PASSPHRASE=' "$APP_DIR/.env"
  echo "   Sans elle, les sauvegardes sont illisibles."
fi
if [ "${NEW_KEY:-0}" = 1 ]; then
  echo; echo "──── Clé privée pour le secret VPS_SSH_KEY (copiez-la, elle ne sera plus affichée) ────"
  cat "$KEY"; echo "──────────────────────────────────────────────────────────────────────────────"
  rm -f "$KEY"   # la clé publique reste autorisée ; la clé privée ne reste pas sur le serveur
fi
