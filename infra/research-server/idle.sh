#!/usr/bin/env bash
# Stops the server after 40 minutes with nobody using it and nothing running. A server whose
# app does not answer is stopped after 90 minutes, so a fault never costs a month.
set -u
up=$(cut -d. -f1 /proc/uptime)
idle=$(curl -s -m 10 http://127.0.0.1:8895/healthz | sed -n 's/.*"idle_s": *\([0-9]*\).*/\1/p')
if [ -n "$idle" ]; then [ "$idle" -ge 2400 ] || exit 0; else [ "$up" -ge 5400 ] || exit 0; fi
systemctl stop research.service
/usr/local/sbin/research-backup || { [ -n "$idle" ] && systemctl start research.service && exit 1; }
systemctl poweroff
