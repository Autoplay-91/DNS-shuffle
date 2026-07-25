#!/bin/bash
# DNS Shuffle Client Agent Installer
# Run this on each client machine to set up auto-start

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_FILE="$HOME/.config/systemd/user/dns-shuffle-agent.service"

echo "Installing DNS Shuffle Client Agent..."

mkdir -p "$HOME/.config/systemd/user"

cat > "$SERVICE_FILE" << EOF
[Unit]
Description=DNS Shuffle Client Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$SCRIPT_DIR
ExecStart=/usr/bin/python3 $SCRIPT_DIR/client_agent.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable dns-shuffle-agent.service
systemctl --user start dns-shuffle-agent.service

echo ""
echo "Done! Agent is running and will auto-start on boot."
echo "Logs: journalctl --user -u dns-shuffle-agent -f"
echo "Stop:  systemctl --user stop dns-shuffle-agent"
