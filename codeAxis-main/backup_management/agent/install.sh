#!/usr/bin/env bash
# CodeAxis Backup Agent installer (run as root on the Ubuntu device).
# Installs the agent to /opt/codeaxis-backup-agent with a dedicated
# unprivileged system user, restricted SFTP pull account and systemd timer.
set -euo pipefail

AGENT_HOME="/opt/codeaxis-backup-agent"
DATA_DIR="/var/lib/codeaxis-backup-agent"
CONFIG_SRC="$(dirname "$0")/config.example.yaml"
SERVICE_SRC="$(dirname "$0")/codeaxis-backup-agent.service"
TIMER_SRC="$(dirname "$0")/codeaxis-backup-agent.timer"
AGENT_SRC="$(dirname "$0")/agent.py"
RUN_USER="codeaxis-backup"

if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

echo "==> Creating system user ${RUN_USER} (no shell, restricted)"
if ! id -u "$RUN_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$RUN_USER"
fi
mkdir -p "$DATA_DIR/backups" "$DATA_DIR/.ssh" "$AGENT_HOME"
chown -R "$RUN_USER:$RUN_USER" "$DATA_DIR"
chmod 700 "$DATA_DIR" "$DATA_DIR/.ssh"

echo "==> Installing agent files to ${AGENT_HOME}"
install -m 0755 "$AGENT_SRC" "$AGENT_HOME/agent.py"
install -m 0644 "$(dirname "$0")/requirements.txt" "$AGENT_HOME/requirements.txt"
install -m 0644 "$(dirname "$0")/README.md" "$AGENT_HOME/README.md"

echo "==> Creating virtualenv and installing dependencies"
python3 -m venv "$AGENT_HOME/venv"
"$AGENT_HOME/venv/bin/pip" install --upgrade pip >/dev/null
"$AGENT_HOME/venv/bin/pip" install -r "$AGENT_HOME/requirements.txt"

if [[ ! -f /etc/codeaxis-backup-agent.yaml ]]; then
  install -m 0600 -o "$RUN_USER" -g "$RUN_USER" "$CONFIG_SRC" /etc/codeaxis-backup-agent.yaml
  echo "    EDIT /etc/codeaxis-backup-agent.yaml now (token, server URL, SFTP host)."
else
  echo "    Keeping existing /etc/codeaxis-backup-agent.yaml"
fi

echo "==> Generating device SSH key pair (private key NEVER leaves this device)"
if [[ ! -f "$DATA_DIR/.ssh/id_ed25519" ]]; then
  sudo -u "$RUN_USER" ssh-keygen -t ed25519 -N "" -f "$DATA_DIR/.ssh/id_ed25519" -C "codeaxis-backup@$(hostname)"
fi
chmod 600 "$DATA_DIR/.ssh/id_ed25519"
chmod 644 "$DATA_DIR/.ssh/id_ed25519.pub"

echo "==> Enrolling the public key with the CodeAxis server"
sudo -u "$RUN_USER" "$AGENT_HOME/venv/bin/python" "$AGENT_HOME/agent.py" \
  --config /etc/codeaxis-backup-agent.yaml --enroll || {
    echo "    Enrollment failed - run manually after fixing the config:" >&2
    echo "    sudo -u $RUN_USER $AGENT_HOME/venv/bin/python $AGENT_HOME/agent.py --config /etc/codeaxis-backup-agent.yaml --enroll" >&2
  }

echo "==> Installing systemd service + timer"
install -m 0644 "$SERVICE_SRC" /etc/systemd/system/codeaxis-backup-agent.service
install -m 0644 "$TIMER_SRC" /etc/systemd/system/codeaxis-backup-agent.timer
systemctl daemon-reload
systemctl enable --now codeaxis-backup-agent.timer

echo "==> Done. Check status with: systemctl status codeaxis-backup-agent.timer"
echo "    Logs: journalctl -u codeaxis-backup-agent.service"
