#!/usr/bin/env bash
# Remove the CodeAxis Backup Agent from this device.
# Backup copies in the data directory are KEPT unless --purge is given.
set -euo pipefail

DATA_DIR="/var/lib/codeaxis-backup-agent"
AGENT_HOME="/opt/codeaxis-backup-agent"
RUN_USER="codeaxis-backup"
PURGE=0
[[ "${1:-}" == "--purge" ]] && PURGE=1

if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo $0 [--purge]" >&2
  exit 1
fi

echo "==> Stopping and disabling systemd units"
systemctl disable --now codeaxis-backup-agent.timer 2>/dev/null || true
systemctl disable --now codeaxis-backup-agent.service 2>/dev/null || true
rm -f /etc/systemd/system/codeaxis-backup-agent.service
rm -f /etc/systemd/system/codeaxis-backup-agent.timer
systemctl daemon-reload

echo "==> Removing agent files"
rm -rf "$AGENT_HOME"
rm -f /etc/codeaxis-backup-agent.yaml

if [[ $PURGE -eq 1 ]]; then
  echo "==> Purging data directory (backup copies included)"
  userdel "$RUN_USER" 2>/dev/null || true
  rm -rf "$DATA_DIR"
else
  echo "==> Keeping ${DATA_DIR} (backup copies preserved). Use --purge to delete."
fi

echo "==> Uninstalled. Remember to revoke the device credential in the"
echo "    CodeAxis dashboard (Destinations -> Revoke) so the token and"
echo "    enrolled public key stop working server-side."
