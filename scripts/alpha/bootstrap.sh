#!/usr/bin/env bash
# Prepares a new Ubuntu 24.04 server. Run as root; safe to run again.
#
# It installs Docker and Tailscale, creates the user that runs the deployment, allows
# SSH keys only (no passwords, no root), opens only ports 22, 80 and 443, turns on
# security updates and schedules the nightly backup. It never asks for or prints a
# secret. Tailscale is signed in by hand (the runbook), then this runs again to publish
# the admin tool and the Temporal UI inside your tailnet.
#
#   SSH_PUBLIC_KEY_FILE  the deploy user's keys (default: root's authorized_keys)
set -euo pipefail

DEPLOY_USER="${DEPLOY_USER:-genial}"
GENIAL_HOME="${GENIAL_HOME:-/opt/genial}"
SSH_PUBLIC_KEY_FILE="${SSH_PUBLIC_KEY_FILE:-/root/.ssh/authorized_keys}"
# Tests run the script against a copy of the system's folders.
ROOT="${BOOTSTRAP_ROOT:-}"
ADMIN_PORT=8400 # fixed: the same as docker-compose.alpha.yml's defaults
TEMPORAL_UI_PORT=8233

step() { printf '\n== %s\n' "$*"; }
fail() {
  echo "bootstrap: $*" >&2
  exit 1
}

[ "$(id -u)" = 0 ] || fail "run it as root"
# shellcheck source=/dev/null
. "$ROOT/etc/os-release"
[ "${ID:-}" = ubuntu ] || fail "this is for Ubuntu"
# Without a key, turning passwords off would lock everyone out.
grep -qE '^(ssh-|ecdsa-|sk-)' "$SSH_PUBLIC_KEY_FILE" 2>/dev/null ||
  fail "no SSH public key in $SSH_PUBLIC_KEY_FILE: add yours first"

step "Packages and security updates"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q ca-certificates curl git ufw unattended-upgrades python3
cat >"$ROOT/etc/apt/apt.conf.d/20auto-upgrades" <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
CONF

step "Docker and Tailscale, from their own package repositories"
install -d -m 755 "$ROOT/etc/apt/keyrings"
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$ROOT/etc/apt/keyrings/docker.asc"
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
  >"$ROOT/etc/apt/sources.list.d/docker.list"
curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/$VERSION_CODENAME.noarmor.gpg" \
  -o "$ROOT/usr/share/keyrings/tailscale-archive-keyring.gpg"
curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/$VERSION_CODENAME.tailscale-keyring.list" \
  -o "$ROOT/etc/apt/sources.list.d/tailscale.list"
apt-get update -q
apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin tailscale
install -d -m 755 "$ROOT/etc/docker"
if [ ! -f "$ROOT/etc/docker/daemon.json" ]; then
  cat >"$ROOT/etc/docker/daemon.json" <<'CONF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "5" }
}
CONF
  systemctl restart docker
fi
systemctl enable --now docker tailscaled

step "The deploy user"
id "$DEPLOY_USER" >/dev/null 2>&1 || adduser --disabled-password --gecos "" "$DEPLOY_USER"
# Docker gives root on this machine, so the user also gets sudo: no pretence otherwise.
usermod -aG docker "$DEPLOY_USER"
echo "$DEPLOY_USER ALL=(ALL) NOPASSWD:ALL" >"$ROOT/etc/sudoers.d/90-genial"
chmod 440 "$ROOT/etc/sudoers.d/90-genial"
visudo -cf "$ROOT/etc/sudoers.d/90-genial" >/dev/null
home="$ROOT/home/$DEPLOY_USER"
install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$home/.ssh"
if [ ! -s "$home/.ssh/authorized_keys" ]; then
  install -m 600 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$SSH_PUBLIC_KEY_FILE" "$home/.ssh/authorized_keys"
fi
install -d -m 750 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$ROOT$GENIAL_HOME"
# Keys for the containers (the Drive key, TLS certificates). They run as another user, so
# its files must be world-readable (chmod 644); the folder lets others in without listing
# it (711), and only the deploy user can add to it. The settings file isn't in here.
install -d -m 711 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$ROOT$GENIAL_HOME/secrets"
# drive/ goes only to the one-off commands, tls/ to what talks to Temporal or a database
# over TLS (certificates, CA files).
for folder in drive tls; do
  install -d -m 711 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$ROOT$GENIAL_HOME/secrets/$folder"
done

# Where `personas export` writes before the owner copies it away (ADR 0047). Owned by the
# containers' user (10001), private: it holds the testers' comments.
install -d -m 700 -o 10001 -g 10001 "$ROOT$GENIAL_HOME/exports"

step "SSH: keys only, no root"
# The first value read wins, so this file must sort before cloud-init's.
cat >"$ROOT/etc/ssh/sshd_config.d/00-genial.conf" <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PubkeyAuthentication yes
X11Forwarding no
CONF
sshd -t || fail "the SSH settings are invalid: SSH wasn't reloaded"
effective="$(sshd -T)"
for setting in "passwordauthentication no" "permitrootlogin no"; do
  printf '%s\n' "$effective" | grep -qix "$setting" ||
    fail "SSH still doesn't have '$setting': another file overrides it"
done
systemctl reload ssh

step "Firewall: 22, 80 and 443 only"
# Docker's published ports skip these rules: docker-compose.alpha.yml only publishes
# Caddy's beyond this machine, and deploy.sh refuses anything else.
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
# Your own devices, over Tailscale.
ufw allow in on tailscale0
ufw --force enable

step "Nightly backup"
cat >"$ROOT/etc/systemd/system/genial-backup.service" <<CONF
[Unit]
Description=Back up the GenIAL databases
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$DEPLOY_USER
ExecStart=$GENIAL_HOME/live/scripts/alpha/backup.sh
CONF
cat >"$ROOT/etc/systemd/system/genial-backup.timer" <<'CONF'
[Unit]
Description=Back up the GenIAL databases every night

[Timer]
OnCalendar=*-*-* 02:30:00 UTC
RandomizedDelaySec=15m
# Runs at the next start if the server was off.
Persistent=true

[Install]
WantedBy=timers.target
CONF
systemctl daemon-reload
systemctl enable --now genial-backup.timer

step "Tailscale"
if tailscale status >/dev/null 2>&1; then
  # Inside your tailnet only (WireGuard encrypts it). Never `tailscale funnel`, which
  # would put them on the internet.
  tailscale serve --bg --http="$ADMIN_PORT" "http://127.0.0.1:$ADMIN_PORT"
  tailscale serve --bg --http="$TEMPORAL_UI_PORT" "http://127.0.0.1:$TEMPORAL_UI_PORT"
  tailscale serve status
else
  echo "Not signed in. Run 'sudo tailscale up', then run this script again."
fi

cat <<INFO

Done. Before closing this session, check in another terminal that this works:
  ssh $DEPLOY_USER@<server>
Then follow docs/runbooks/alpha-hosting.md.
INFO
