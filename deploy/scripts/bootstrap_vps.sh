#!/usr/bin/env bash
# =============================================================================
#  Opportora — préparation et sécurisation du serveur (appelé par install.sh).
#  Ubuntu 22.04 / 24.04 ou Debian 12. Idempotent : peut être relancé sans risque.
#    bash bootstrap_vps.sh --domain opportora.com [--skip-hardening] [--no-ssh-hardening]
# =============================================================================
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=lib.sh
. "$HERE/lib.sh"

DOMAIN="" HARDEN=1 HARDEN_SSH=1 DEPLOY_USER=deploy
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN=$2; shift 2 ;;
    --skip-hardening) HARDEN=0; shift ;;
    --no-ssh-hardening) HARDEN_SSH=0; shift ;;
    *) die "Option inconnue : $1" ;;
  esac
done
[ "$(id -u)" = 0 ] || die "À lancer en root (sudo)."
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a

step "Paquets système"
apt-get update -q
[ "$HARDEN" = 1 ] && apt-get -yq -o Dpkg::Options::=--force-confold upgrade
PKGS=(ca-certificates curl git jq openssl cron dnsutils gnupg lsb-release sudo iproute2 util-linux logrotate)
[ "$HARDEN" = 1 ] && PKGS+=(ufw fail2ban unattended-upgrades auditd needrestart)
apt-get install -yq --no-install-recommends "${PKGS[@]}" >/dev/null
systemctl enable --now cron >/dev/null 2>&1 || true
ok "Paquets à jour"

if [ "$HARDEN" = 1 ]; then
  step "Mises à jour de sécurité automatiques"
  cat > /etc/apt/apt.conf.d/20auto-upgrades <<'APT'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
APT
  ok "Correctifs de sécurité appliqués chaque nuit"

  step "Durcissement du noyau"
  cat > /etc/sysctl.d/90-opportora.conf <<'SYS'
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
  sysctl --system >/dev/null 2>&1 || true
  systemctl enable --now auditd >/dev/null 2>&1 || true
  timedatectl set-timezone UTC >/dev/null 2>&1 || true
  ok "Paramètres du noyau durcis, horloge en UTC"
fi

step "Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh >/dev/null
fi
docker compose version >/dev/null 2>&1 || apt-get install -yq docker-compose-plugin >/dev/null
mkdir -p /etc/docker
if [ ! -f /etc/docker/daemon.json ] || ! grep -q opportora /etc/docker/daemon.json; then
  cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "5" }, "live-restore": true,
  "no-new-privileges": true, "userland-proxy": false, "labels": ["managed-by=opportora"] }
JSON
  systemctl enable docker >/dev/null 2>&1 || true
  systemctl restart docker
fi
ok "$(docker --version | cut -d, -f1), $(docker compose version --short 2>/dev/null | sed 's/^/Compose /')"

step "Mémoire d'échange"
if ! swapon --show | grep -q .; then
  MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
  SWAP_GB=$(( MEM_MB < 8000 ? 4 : 2 ))
  fallocate -l "${SWAP_GB}G" /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  echo 'vm.swappiness=10' > /etc/sysctl.d/99-swap.conf && sysctl -w vm.swappiness=10 >/dev/null
  ok "Fichier d'échange de ${SWAP_GB} Go créé"
else
  ok "Mémoire d'échange déjà présente"
fi

step "Utilisateur de déploiement « $DEPLOY_USER »"
id "$DEPLOY_USER" >/dev/null 2>&1 || adduser --disabled-password --gecos "" "$DEPLOY_USER" >/dev/null
usermod -aG docker "$DEPLOY_USER"
install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh"
AUTH=/home/$DEPLOY_USER/.ssh/authorized_keys
touch "$AUTH"
[ -f /root/.ssh/authorized_keys ] && cat /root/.ssh/authorized_keys >> "$AUTH"
sort -u -o "$AUTH" "$AUTH"
chown -R "$DEPLOY_USER:$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh" && chmod 600 "$AUTH"
# Droits limités : le compte de déploiement peut seulement lancer l'outil de pilotage en root
cat > /etc/sudoers.d/opportora <<SUDO
$DEPLOY_USER ALL=(root) NOPASSWD: /usr/local/bin/opportora
SUDO
chmod 440 /etc/sudoers.d/opportora
visudo -cf /etc/sudoers.d/opportora >/dev/null
ok "Compte $DEPLOY_USER prêt (membre du groupe docker)"

if [ "$HARDEN" = 1 ]; then
  step "Pare-feu et protection contre les attaques par force brute"
  ufw default deny incoming >/dev/null && ufw default allow outgoing >/dev/null
  ufw allow OpenSSH >/dev/null && ufw allow 80/tcp >/dev/null && ufw allow 443/tcp >/dev/null && ufw allow 443/udp >/dev/null
  ufw --force enable >/dev/null
  cat > /etc/fail2ban/jail.d/opportora.local <<'F2B'
[sshd]
enabled = true
maxretry = 4
bantime = 1h
[recidive]
enabled = true
bantime = 1w
findtime = 1d
F2B
  systemctl enable fail2ban >/dev/null 2>&1 || true
  systemctl restart fail2ban
  ok "Seuls SSH, HTTP et HTTPS sont ouverts ; fail2ban actif"

  if [ "$HARDEN_SSH" = 1 ] && [ -s /root/.ssh/authorized_keys ]; then
    cat > /etc/ssh/sshd_config.d/99-opportora.conf <<'CONF'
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
    if sshd -t 2>/dev/null; then systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true
      ok "SSH : connexion par clé uniquement"
    else rm -f /etc/ssh/sshd_config.d/99-opportora.conf; warn "Configuration SSH refusée par sshd : laissée inchangée"; fi
  else
    warn "Aucune clé SSH dans /root/.ssh/authorized_keys : connexion par mot de passe laissée active."
    warn "Ajoutez votre clé (ssh-copy-id root@serveur) puis relancez l'installation pour la désactiver."
  fi
fi
ok "Serveur prêt${DOMAIN:+ pour $DOMAIN}"
