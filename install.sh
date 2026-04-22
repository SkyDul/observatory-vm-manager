#!/bin/bash
# ============================================
#  Observatory VM Agent — Installer
# ============================================

if [ "$EUID" -ne 0 ]; then
    echo "Jalankan sebagai root: sudo bash install.sh <BACKEND_URL> <VM_TOKEN>"
    exit 1
fi

if [ -z "$1" ] || [ -z "$2" ]; then
    echo "Usage: sudo bash install.sh <BACKEND_URL> <VM_TOKEN>"
    echo "Contoh: sudo bash install.sh http://dashboard.example.com YOUR_TOKEN"
    exit 1
fi

BACKEND_URL=$1
VM_TOKEN=$2
INSTALL_DIR="/opt/vm-monitor-agent"

echo "================================================"
echo "  Observatory VM Agent — Instalasi"
echo "  Backend: $BACKEND_URL"
echo "================================================"

# Stop service lama jika ada
systemctl stop log-agent.service 2>/dev/null
systemctl disable log-agent.service 2>/dev/null

# Buat direktori dan download agent
mkdir -p "$INSTALL_DIR"
echo "Mengunduh file agent dari $BACKEND_URL/setup/agent.py..."

if command -v curl &> /dev/null; then
    curl -sL -o "$INSTALL_DIR/agent.py" "$BACKEND_URL/setup/agent.py"
else
    wget -qO "$INSTALL_DIR/agent.py" "$BACKEND_URL/setup/agent.py"
fi

if [ ! -s "$INSTALL_DIR/agent.py" ]; then
    echo "ERROR: Gagal mengunduh agent.py dari server. Pastikan port server dapat diakses."
    exit 1
fi

chmod +x "$INSTALL_DIR/agent.py"

# Buat systemd service
cat > /etc/systemd/system/log-agent.service <<EOF
[Unit]
Description=Observatory VM Monitoring Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
Environment=PYTHONUNBUFFERED=1
Environment=BACKEND_URL=$BACKEND_URL
Environment=VM_TOKEN=$VM_TOKEN
ExecStart=/usr/bin/python3 -u $INSTALL_DIR/agent.py
Restart=on-failure
RestartSec=10
StartLimitIntervalSec=300
StartLimitBurst=5

# Logging — batasi log output agent sendiri
StandardOutput=journal
StandardError=journal
SyslogIdentifier=observatory-agent

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable log-agent.service
systemctl start log-agent.service

echo ""
echo "✓ Agent berhasil dipasang dan dijalankan!"
echo "  Cek status: systemctl status log-agent.service"
echo "  Lihat log:  journalctl -u log-agent.service -f"
echo ""
