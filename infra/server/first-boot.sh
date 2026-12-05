# First boot of thermocline's instance (ADR 0054). thermocline_infra/server.py puts this in the
# user data, after `set -euo pipefail` and the lines that write /etc/thermocline/infra.env.
# It runs once. Everything after it comes from the image: the deploy document pulls an image by
# digest and runs the installer inside it (deploy/install.sh).

# Docker, logging to the journal (journalctl -u thermocline), from Amazon Linux's own packages.
dnf install -y docker
install -d -m 755 /etc/docker
cat >/etc/docker/daemon.json <<'JSON'
{ "log-driver": "journald" }
JSON
systemctl enable --now docker

# 1 GiB of swap: a t4g.micro has 1 GiB of memory, and a deploy briefly holds two images.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=1024 status=none
  chmod 600 /swapfile
  mkswap /swapfile
  echo '/swapfile none swap defaults 0 0' >>/etc/fstab
fi
swapon --show=NAME --noheadings | grep -qx /swapfile || swapon /swapfile

# The database's folder, owned by the image's unprivileged user (uid 10001, Dockerfile);
# Caddy's certificates; the releases the deploy document unpacks.
install -d -m 750 -o 10001 -g 10001 /var/lib/thermocline
install -d -m 700 /var/lib/caddy
install -d -m 755 /opt/thermocline/releases
