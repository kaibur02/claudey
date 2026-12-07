#!/bin/sh
# Build a versioned release and install it for this user. Does not enable start at login.
# Usage: ops/install.sh
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$repo/services/worldd/worldd/__init__.py")
lib="$HOME/.local/lib/claudey"
release="$lib/$version"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"

echo "Building viewer…"
(cd "$repo/apps/viewer" && npm ci --no-audit --no-fund >/dev/null && npm run build >/dev/null)

echo "Building release $version…"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
(cd "$repo" && uv build --wheel --out-dir "$work" >/dev/null 2>&1 && uv export --frozen --no-dev --no-emit-project > "$work/requirements.txt")

was_running=no
systemctl --user is-active --quiet claudey.service && was_running=yes && systemctl --user stop claudey.service
# Keep the data safe before replacing the program.
if [ -f "$data/claudey/world.db" ]; then
  cp -a "$data/claudey/world.db" "$data/claudey/world.db.before-$version"
fi

rm -rf "$release.new"
mkdir -p "$release.new"
uv venv --quiet --python 3.14 "$release.new/venv"
uv pip install --quiet --python "$release.new/venv/bin/python" --require-hashes -r "$work/requirements.txt"
uv pip install --quiet --python "$release.new/venv/bin/python" --no-deps "$work"/*.whl
cp -r "$repo/apps/viewer/dist" "$release.new/viewer"
cp "$repo/README.md" "$repo/ops/launch.sh" "$repo/apps/viewer/public/icon.svg" "$release.new/"
cp "$work/requirements.txt" "$release.new/"
chmod +x "$release.new/launch.sh"
(cd "$release.new" && find viewer requirements.txt launch.sh -type f -exec sha256sum {} + > SHA256SUMS)
rm -rf "$release"
mv "$release.new" "$release"
# venv scripts carry absolute paths from before the rename
sed -i "s|$release.new|$release|g" "$release"/venv/bin/* 2>/dev/null || true
ln -sfn "$release" "$lib/current"

mkdir -p "$HOME/.local/bin" "$config/systemd/user" "$data/applications"
ln -sfn "$lib/current/venv/bin/claudey" "$HOME/.local/bin/claudey"
cp "$repo/ops/claudey.service" "$config/systemd/user/claudey.service"
cat > "$data/applications/claudey.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Claudey
Comment=Visit Claudey in his room
Exec=$lib/current/launch.sh
Icon=$lib/current/icon.svg
Terminal=false
Categories=Game;
DESKTOP
systemctl --user daemon-reload
[ "$was_running" = yes ] && systemctl --user start claudey.service
echo "Installed. Open 'Claudey' from the app launcher, or run: systemctl --user start claudey && claudey open"
