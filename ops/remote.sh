#!/bin/sh
# Reach Claudey from your own devices over Tailscale (private to your tailnet, never the public internet).
#   ops/remote.sh on [https-port]    ops/remote.sh off    ops/remote.sh status
set -eu
port=${2:-8446}
dropin="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/claudey.service.d/remote.conf"

case "${1:-status}" in
  on)
    info=$(tailscale status --json | python3 -c 'import json,sys
d = json.load(sys.stdin)
me = d["Self"]
print(me["DNSName"].rstrip("."), d["User"][str(me["UserID"])]["LoginName"])')
    name=${info%% *}
    user=${info#* }
    origin="https://$name:$port"
    [ "$port" = 443 ] && origin="https://$name"
    # Refuse a port anything else uses, whether a Serve mapping or a program listening on the Tailscale
    # address itself: a mapping on top of that would silently take over its traffic.
    if ! grep -qsF "$origin\"" "$dropin"; then
      if [ -n "$(ss -Hltn "sport = :$port")" ] || tailscale serve status 2>/dev/null | grep -qF "$origin ("; then
        echo "Port $port is already in use on this computer. Pick another: $0 on <port>" >&2
        exit 1
      fi
    fi
    mkdir -p "$(dirname -- "$dropin")"
    printf '[Service]\nEnvironment="CLAUDEY_REMOTE_ORIGIN=%s"\nEnvironment="CLAUDEY_REMOTE_USER=%s"\n' "$origin" "$user" > "$dropin"
    chmod 600 "$dropin"
    systemctl --user daemon-reload
    systemctl --user try-restart claudey.service
    tailscale serve --bg --https="$port" http://127.0.0.1:8787 >/dev/null
    echo "Open on your phone (with Tailscale connected): $origin"
    ;;
  off)
    if [ -f "$dropin" ]; then
      origin=$(sed -n 's/^Environment="CLAUDEY_REMOTE_ORIGIN=\(.*\)"$/\1/p' "$dropin")
      port=$(printf '%s' "$origin" | sed -n 's/.*:\([0-9]*\)$/\1/p')
      tailscale serve --https="${port:-443}" off >/dev/null
      rm -f "$dropin"
      systemctl --user daemon-reload
      systemctl --user try-restart claudey.service
    fi
    echo "Claudey is only reachable on this computer."
    ;;
  status)
    if [ -f "$dropin" ]; then
      sed -n 's/^Environment="CLAUDEY_REMOTE_ORIGIN=\(.*\)"$/Reachable at: \1/p' "$dropin"
    else
      echo "Claudey is only reachable on this computer."
    fi
    ;;
  *)
    echo "usage: $0 on [https-port] | off | status" >&2
    exit 2
    ;;
esac
