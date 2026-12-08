# Cloud providers

Claudey runs on local rules. Two optional things can use a model, and everything is **off** until you
turn it on yourself:

- **Chat:** Claude Haiku (API key) or your ChatGPT plan.
- **Making things:** your Claude Code, Codex or Antigravity sign-in makes one picture or page per project.

## Chat

| | Claude Haiku | ChatGPT plan |
|---|---|---|
| Connect | `claudey providers connect haiku` | `claudey providers connect chatgpt` |
| Billing | Per token to your Anthropic Console account. Claude Pro includes no API credit | Your plan's limits. Plus has a five-hour limit shared with your other apps and Codex |
| In Settings | Choose it under *Talking to you* and turn on *Allow paid API use* | Choose it under *Talking to you* and turn *Strict* off |
| Limits | Replies per window (30) and a daily spending ceiling (25 cents) | Replies per window (30). OpenAI's preview accepts no reply length limit |

**Sent with each reply:** up to 12 recent messages, what he is doing, the title of his last finished
work, up to five non-private memories, what is on his list and the commands he understands, and his
personality and current mood in words ([personality.md](personality.md)), capped at
about 13 KB. **Never sent:** private diary pages,
your files, private memories. Turning a route on sends your conversation to that company.

The model writes his words and picks from a fixed list of commands (docs/commands.md). Likes and
dislikes are still learned locally. If a reply
takes more than 25 seconds, fails, is refused or is over a limit, he answers with local rules, and the
Inbox says why. A message is never sent twice. Stop and Pause cancel a reply in progress.

`claudey providers disconnect <name>` removes the key, or signs out and revokes the ChatGPT session.
Credentials live in `~/.local/share/claudey/secrets/` (owner-only). Backups never include them, so
connect again after a restore. `ops/uninstall.sh` keeps them unless you pass `--purge`; disconnect first
if you mean to remove them.

The ChatGPT route is OpenAI's preview of
[Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source) for locally run
apps. Whether your account is accepted is only known once you connect.

**Gemini** has no chat route: your Gemini subscription is reachable only through Antigravity, which is
for discrete tasks. Chat through Gemini would need a separately billed API key, not built.

## Making things: what a provider is used for

- **Creative work only**: one job per project, which paints the whole picture or writes the whole page.
  If it is refused or fails, local rules finish the piece.
- **Not chat, planning or reflection.** These subscription programs are meant for discrete tasks
  (specification section 8). Chat has its own routes, above.
- **Sent:** the project's title, subject, background and colours (or the kind of writing), and your
  description if you asked for the piece. His mood in a few words goes with writing, and with everything
  he makes while intense feelings are on. **Never sent:** your messages, memories, files, or anything about a private page.

## Turn a creative route on

1. On the provider's website, switch off extra usage, overage and paid credits for the account.
   This app cannot check that, and cannot stop a charge the provider is allowed to make.
2. In a terminal, `claudey providers test claude` (or `codex`, `gemini`). It refuses an API-key sign-in
   (it cannot tell for Antigravity), shows exactly what will be sent, asks you twice, sends one real
   request for a small painting and records the result in `~/.local/share/claudey/providers.json`.
3. In Settings: choose it as the creative route, turn **Strict** off (subscriptions have no enforceable
   token or cost ceiling; attempts and run time are still capped), and set the cloud limits. A gentle
   start: window 60 minutes, 2 attempts, 1 at once, 180 seconds of run time, give up after 90 seconds.

`claudey providers` lists the state; `claudey providers off <name>` removes one. Stop and Pause cancel
running jobs. The fin of the provider at work glows.

A route turns itself off if its program is updated or you switch account in Omarchy's account switcher,
until you test it again. It rests for an hour after a usage-limit answer, and stays off after a sign-out.

## How a job is contained

An empty temporary directory, a fresh environment without API keys, its own process group, a deadline,
and an answer that must fit a fixed shape before it becomes ordinary paint or notebook actions.

| Program | Restrictions |
|---|---|
| `/usr/lib/claude-code/claude` | print mode, no tools, safe mode, no MCP servers or user settings, no saved session |
| `/usr/lib/openai-codex/bin/codex` | `exec`, ephemeral, ignores your config and rules, read-only sandbox, shell, apps, plugins, hooks, browser, computer use and web search disabled |
| `/usr/bin/agy` | print mode, sandbox, slash commands off, never skips permissions |

**Antigravity is weaker:** it has no switch that removes its tools. Headless, it refuses what needs
permission, but your existing allow rules and plugins still load.

The wrapper scripts on `PATH` are deliberately not used. In particular the Omarchy account dispatcher
deletes itself if it cannot find the real program in `PATH`.

These programs are not network-restricted beyond their own behaviour.

## Not yet qualified

Neither chat route has been used with a real account; both are tested against stand-in servers only.

The command lines were checked with no account and no network: each program accepts them and reports
"not signed in" in the format the app expects. A successful answer from each real service is only
proven when you run its test. The test runs from your shell, so also watch the first job made by the
background service (Activity tab).

## Adding another provider

Add a `Provider` entry in `services/worldd/worldd/providers.py` with its `command`, `environment` and
`parse` cases, a stand-in test in `tests/test_providers.py`, and a material in the character manifest's
`providerMaterials` if he should glow for it.
