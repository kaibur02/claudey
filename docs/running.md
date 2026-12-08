# Running, developing and looking after Claudey

## Use it

Open **Claudey** from the app launcher. The first time, press **Send me a code** and type the code from
the desktop notification. From a terminal:

| Command | What it does |
|---|---|
| `systemctl --user start claudey` | wake his world (not started at login unless you enable it) |
| `claudey open` | open the viewer |
| `claudey code` | print a sign-in code |
| `claudey status` | daemon health |
| `claudey pause` / `resume` | freeze and carry on |
| `claudey stop` / `reset-stop` | emergency stop (stays stopped across restarts) |
| `claudey backup` | verified backup (also made daily, seven kept) |
| `journalctl --user -u claudey` | logs |

To start him at login: `systemctl --user enable claudey`. Logging out can end user services, and while
the PC is suspended or off, no time passes for him.

## Install, upgrade, remove

    ops/install.sh        # builds and installs the version in this folder
    ops/uninstall.sh      # keeps his world; add --purge to delete it

Needs `uv`, `npm` and Python 3.14.

| What | Where |
|---|---|
| Program (versioned) | `~/.local/lib/claudey/` |
| His world: database, artwork, backups, admin token | `~/.local/share/claudey/` |
| Service | `~/.config/systemd/user/claudey.service` |
| Launcher | `~/.local/share/applications/claudey.desktop` |

Upgrades save a verified copy of the database as `world.db.before-<version>` first. To roll back, stop the
service, reinstall the older checkout, replace `world.db` with that copy and delete `world.db-wal` and
`world.db-shm`. Or restore a backup as below.

## Restore a backup

    systemctl --user stop claudey
    mv ~/.local/share/claudey ~/.local/share/claudey.old
    claudey --home ~/.local/share/claudey restore ~/.local/share/claudey.old/backups/backup-…
    systemctl --user start claudey

A restored world comes up **Stopped**. Run `claudey reset-stop`, then `claudey resume`.

## Develop

    uv sync && (cd apps/viewer && npm ci && npm run build)
    CLAUDEY_HOME=/tmp/claudey-dev uv run claudey --port 8790 serve   # foreground
    uv run pytest                                                    # includes browser tests
    CLAUDEY_BROWSER=firefox uv run pytest tests/test_viewer_e2e.py   # after: uv run playwright install firefox
    uv run python ops/gen_contracts.py                               # after changing contracts.py
    blender -b -P assets/characters/claudey/build_claudey.py                  # after changing the model

Develop the viewer with `npm run watch` and load it from the daemon, not from the Vite dev server: the
daemon's Host, Origin and content security checks expect one local origin.

## On your phone

`ops/remote.sh on` gives him a private HTTPS address on your Tailscale network (port 8446 by default),
forwarded to this computer. Nothing is put on the public internet. Only your own Tailscale account is
accepted, and each device signs in once with a code (`claudey code`), lasting 30 days.
`ops/remote.sh off` removes it. To have him running after a restart: `systemctl --user enable claudey`.

## Talking and sounds

Press and hold the microphone (or tap, talk, tap) and your words appear in the message box to check and
send. Set it up once with `claudey voice setup` (needs Voxtype, which Omarchy ships, and downloads a
148 MB speech model). The audio is turned into text on this computer and is neither stored nor sent
anywhere; the text you send is an ordinary message, so a chat provider sees it like anything typed.

He chatters as his replies appear. Turn it off with the speaker button, or set the volume in Settings.

## How he decides

Music and his noises: [sound-and-music.md](sound-and-music.md).

Click his easel (or the framed picture) to see his paintings, or his computer to see what he wrote and built there. The newest comes up first, with the earlier ones in a row underneath; the framed picture always shows his latest finished painting.

See [docs/commands.md](commands.md): what you can ask (including things built on his computer), how it is carried out and where to tune him.

## Change his home or his looks

- [Renovating, expanding, going outdoors](extending-the-world.md)
- [Adjusting or replacing the character](character-pipeline.md)

## Cloud providers (optional, off by default)

See [docs/providers.md](providers.md).

## Layout

| Path | Contents |
|---|---|
| `services/worldd` | the daemon: world, autonomy, tools, memory, budgets, HTTP and WebSocket |
| `apps/viewer` | React and Three.js viewer |
| `packages/contracts` | JSON Schema and TypeScript generated from the daemon's models |
| `assets/characters` | each look: Blender build script, GLB, rig manifest and expressions |
| `ops` | install, service unit, contract generator |
| `tests` | acceptance tests named by story (S01–S10), contracts, browser tests |
| `services/runner`, `training` | reserved for later milestones (code runner, motion learning) |
| `docs` | acceptance report and reference art |

## His pace and what he does on his own

**Settings → Pace and visits → Minutes between projects** takes a set time (`15`) or a range (`45-85`),
which gives a new random wait each time. The wait counts from when he starts something. Choosing a
profile replaces it with that profile's set time.

On his own he paints twelve subjects, writes poems, stories, ideas, diary pages, haiku, letters,
recipes and field notes, naps, and has small habits around the room. If a making-things helper is set
up he may also invent a little game: at most one every six hours, within your limits for outside
services, and only while you watch if that box is ticked. Untick "He may invent little games himself"
to stop it. The list of ideas is in `services/worldd/worldd/habits.py`.
