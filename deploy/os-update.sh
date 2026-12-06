#!/bin/bash
# Brings the host to the latest Amazon Linux 2023 release, and reboots if anything changed
# (ADR 0061). Weekly from thermocline-os-update.timer, an hour or more after the nightly
# backup, so the newest copy in the bucket is from before the update.
#
# Amazon Linux 2023 stays on the release it launched with: a plain `dnf upgrade` finds
# nothing, so the release is asked for by name. A whole release is taken, not only its
# security fixes: releases are tested as sets. The reboot is what makes a new kernel, C
# library or Docker take effect; systemd brings Docker, the app, Caddy and the timers back.
set -euo pipefail

installed() { rpm -qa | sort | cksum; }

before="$(installed)"
dnf -y upgrade --releasever=latest
if [ "$(installed)" = "$before" ]; then
  echo "os-update: nothing to update"
  exit 0
fi
echo "os-update: packages changed; rebooting"
systemctl reboot
