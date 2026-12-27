#!/usr/bin/env bash
# Puts the service and its timers on the server. Run by the first boot and by every update.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
install -m 755 "$here"/{prepare,backup,idle}.sh /usr/local/sbin/ 
for f in prepare backup idle; do mv "/usr/local/sbin/$f.sh" "/usr/local/sbin/research-$f"; done
cat > /etc/systemd/system/research.service <<U
[Unit]
Description=Climbing research app
After=network-online.target snapd.service
Wants=network-online.target
StartLimitIntervalSec=0
[Service]
User=research
WorkingDirectory=-/opt/research/current
ExecStartPre=+/usr/local/sbin/research-prepare
# "-": prepare writes it just before the app starts; without it the app stays on localhost
EnvironmentFile=-/run/research.env
ExecStart=/opt/research/venv/bin/python -m research.api
Restart=always
RestartSec=30
TimeoutStartSec=1800
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=/var/lib/research
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
U
timer() { # name, every
  printf '[Service]\nType=oneshot\nExecStart=/usr/local/sbin/research-%s\n' "$1" > "/etc/systemd/system/research-$1.service"
  printf '[Timer]\nOnBootSec=%s\nOnUnitInactiveSec=%s\n[Install]\nWantedBy=timers.target\n' "$2" "$2" > "/etc/systemd/system/research-$1.timer"
}
timer backup 10min
timer idle 2min
systemctl daemon-reload
systemctl enable --now research-backup.timer research-idle.timer
systemctl enable research.service
[ "${1:-}" = update ] || systemctl start --no-block research.service
