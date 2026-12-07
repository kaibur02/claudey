# Cloud providers

Claudey runs on local rules. Optionally, your own Claude Code, Codex or Antigravity sign-in can make
one picture or page per project. All three are **off** until you check them yourself.

## What a provider is used for

- **Creative work only**: one job per project, which paints the whole picture or writes the whole page.
  If it is refused or fails, local rules finish the piece.
- **Not chat, planning or reflection.** Conversation stays local. These subscription programs are
  meant for discrete tasks (specification section 8); chat through a model would need a separately
  billed API route or a local model, neither of which is built.
- **Sent:** the project's title, subject, background and colours (or the kind of writing).
  **Never sent:** your messages, memories, files, or anything about a private page.

## Turn one on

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

The command lines were checked with no account and no network: each program accepts them and reports
"not signed in" in the format the app expects. A successful answer from each real service is only
proven when you run its test. The test runs from your shell, so also watch the first job made by the
background service (Activity tab).

## Adding another provider

Add a `Provider` entry in `services/worldd/worldd/providers.py` with its `command`, `environment` and
`parse` cases, a stand-in test in `tests/test_providers.py`, and a material in the character manifest's
`providerMaterials` if he should glow for it.
