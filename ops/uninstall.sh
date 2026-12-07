#!/bin/sh
# Remove the program. His world is kept unless you pass --purge.
set -eu
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
"$(dirname -- "$0")/remote.sh" off 2>/dev/null || true
systemctl --user disable --now claudey.service 2>/dev/null || true
rm -f "$config/systemd/user/claudey.service" "$data/applications/claudey.desktop" "$HOME/.local/bin/claudey"
rm -rf "$HOME/.local/lib/claudey"
systemctl --user daemon-reload
if [ "${1:-}" = "--purge" ]; then
  rm -rf "$data/claudey"
  echo "Removed, including his world and backups."
else
  echo "Removed. His world is still in $data/claudey (delete it with --purge)."
fi
