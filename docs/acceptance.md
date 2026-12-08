# Acceptance report: local MVP and optional providers

Version 0.8.1, 8 December 2026. Reference machine: Ryzen 5 5600X, 32 GB, Radeon RX 9070 XT, Omarchy,
Python 3.14, Chromium 158, Playwright Firefox.

Run everything with `ops/check.sh`. Tests are named by story ID.

## Stories

| Story | Result | Evidence |
|---|---|---|
| S01 close and return | Pass (simulated 30 min) | `test_s01_*`; one greeting across three tabs; hidden, abrupt close and suspend release presence |
| S02 same world after restart | Pass | `test_s02_*`; real `systemctl --user restart` kept identity, project step, artwork and tick count |
| S03 expressive character | Pass. Owner reviewed 2026-12-07: "looks quite nice" | `test_s03_*`, rig lint in `test_assets_and_contracts.py`, `assets/characters/claudey/previews/` |
| S04 chooses and makes things | Pass | `test_s04_*`, `test_first_slice.py` |
| S05 typed messages | Pass | `test_s05_*` (API and browser) |
| S06 live settings and budgets | Pass with mock adapter | `test_s06_*` |
| S07 network and billing control | Pass | `test_s07_*`, `test_providers.py`, `test_chat.py`: nothing can be sent until the owner connects or tests a route |
| S08 inspect and interrupt | Pass | `test_s08_*`; Stop reaps a real worker process group and stays latched on the real service |
| S09 ownership: backup, restore, forget | Pass | `test_s09_*`, `test_ownership.py` |
| S10 tools stay in his world | Pass | `test_s10_*`; browser run shows no CSP or script errors |
| S11 provider adapters | **Built, not qualified** | `test_providers.py`, `test_chat.py`, `test_connect.py` with stand-ins; creative CLIs checked for flags and error format with no account and no network. Each route needs the owner's `claudey providers test` or `connect` |
| S12–S13 | Not in this release | code runner, learned motion |
| Section 18 first runnable slice | Pass | `test_first_slice.py`, including real SIGKILL between commit and delivery |

## Performance (targets from section 13)

| Measure | Result | Target |
|---|---|---|
| First usable view, running service, p95 of 20 | 0.17 s | < 3 s |
| Frame rate, 1920×1080, headless Chromium on the GPU | 60 fps (p99 frame 16.8 ms) | ≥ 30 fps |
| Command acknowledged on screen, p95 of 20 | 64 ms | < 250 ms |
| 30-minute unobserved soak on the installed service: average CPU | 0.15 % of one core | < 2 % |
| Same soak: peak daemon memory (RSS) | 87 MiB | < 250 MiB |

The soak ran the real scheduler (38 478 ticks, one more finished work). About 12 wake-ups a second were
counted, most plausibly the web server's own 10 Hz timer. It ran the build before the last backup and
wish-handling changes.

Disk use grows by roughly 230 KB per painting (every step is kept), a few GB a year if he runs around
the clock.

## Endurance run, 0.11.0 (8 December)

6.0 hours of `ops/soak.py` with 12 browser visits, 2 backups and one forced kill and restart: no problems,
24 works made. Unobserved average CPU 0.16 % of one core (target < 2 %), peak daemon memory 76 MiB
(target < 250 MiB), 50 MiB at the end.

## Not yet verified

- A full 24-hour endurance run. It was shortened to 6 hours at the owner's request (below), so slow growth
  over a day or more has not been ruled out. Upgrades during a run are not covered either.
- Real Omarchy logout/login and suspend/resume (suspend is covered only with a fake clock).
- Power-loss test on the data filesystem.
- Frame rate in a normal on-screen window (measured headless), and in the system Firefox.
- A screen-reader pass. An automated WCAG 2.1 A/AA check (axe-core) of every screen passes in Chromium and
  Firefox; automated checks catch only some problems.
- The ChatGPT route has replied on the owner's account; four made-up messages came back correctly in the command format; any
  paintings by Gemini from requests have worked for the owner. Gemini built a 3D office page (80 s,
  33 KB) that ran in the sandbox without errors, outside his world. The sandbox itself is tested in
  Chromium and Firefox. The owner has since had one built from a request.
- Room changes: Gemini designed two that passed every rule; one was applied in a demo world.
- 0.8.1: chat replies are required to be JSON; checked live on three messages.
- Voice: tested in Chromium with a recording played as the microphone. Not yet tried with the owner's
  microphone or phone; nobody has yet judged how the chatter sounds.
- Owner review of the character and room: given 2026-12-07 ("looks quite nice"); changes can follow docs/character-pipeline.md.

## Differences from the specification

- Section 12 keeps the app on loopback. It still listens only there, but the owner chose to have Tailscale
  forward one HTTPS address to it for their phone (`ops/remote.sh`). That address accepts only requests
  Tailscale marks as the owner's account, refuses the command-line token, and needs the usual sign-in.
  Checked with a phone-sized browser on this PC through that address, not yet from a real phone.
- The durable `events` table is the outbox; consumers keep an `(epoch, seq)` cursor.
- Sign-in uses a desktop notification (or `claudey code`) to show the one-time code; there is no code in any URL.
- Room décor is fixed apart from the framed painting; owner-placed props are not implemented.
- Desktop notifications for notes, CPU/memory budgets in the settings panel (they are fixed in the service
  unit) are not implemented.
- Providers (docs/providers.md): creative work through three CLIs, chat through Claude Haiku (API) or a
  ChatGPT plan. Neither chat route has run against a real account. Not built: model-driven planning or
  reflection, a local model, Gemini chat, and reading account allowance. The Activity tab shows
  which kinds of information, and how much, each cloud run was given.
- Character meshes are rigid-weighted parts with blended fin tips; there are no foot IK or physics.
- Language is rule-based: replies and writing are assembled from templates and real world events.
