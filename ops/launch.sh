#!/bin/sh
# Launcher entry: make sure his world is running, then open the viewer.
set -eu
systemctl --user start claudey.service
i=0
until curl -sf -o /dev/null http://127.0.0.1:8787/healthz; do
  i=$((i + 1))
  if [ "$i" -gt 50 ]; then
    notify-send "Claudey" "His world did not start. See: journalctl --user -u claudey"
    exit 1
  fi
  sleep 0.2
done
exec "$HOME/.local/lib/claudey/current/venv/bin/claudey" open
