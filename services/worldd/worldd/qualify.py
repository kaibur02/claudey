"""`claudey providers`: the owner's consent before anything is sent. Creative routes are checked with
one real test job; chat routes are connected with the owner's own key or sign-in."""
from __future__ import annotations

import getpass
import json
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from . import chat, providers
from .contracts import ACTION_ARGS
from .secrets_store import Secrets

TIMEOUT_S = 90
SMOKE = {"schemaVersion": 1, "role": "creative_design", "deadlineMs": TIMEOUT_S * 1000,
         "context": {"tool": "paint", "title": "Morning Hill", "subject": "hills", "background": "#CFE8F4",
                     "palette": ["#8FC1A0", "#FFD27D", "#FF9E77"]}}


SENDS = ("Each reply sends your recent conversation (up to 12 messages), what he is doing right now and a few\n"
         "of his non-private memories. Private diary pages, your files and other memories stay on this computer.")


def chat_command(home: Path, action: str, name: str, ask, say, secret=getpass.getpass) -> int:
    route = chat.CHATS[name]
    registry, store = providers.Registry(home), Secrets(home / "secrets")
    if action in ("disconnect", "off"):
        confirmed = True
        if name == "chatgpt":
            from . import chatgpt

            confirmed = chatgpt.sign_out(store)
        else:
            store.delete(name)
        registry.save(name, None)
        say(f"{route.label} is disconnected. Nothing further will be sent to it.")
        if not confirmed:
            say("OpenAI did not confirm the sign-out. You can also disconnect Claudey in ChatGPT's settings.")
        return 0
    if action != "connect":
        say(f"{name} is a chat route: use 'claudey providers connect {name}'.")
        return 2

    say(f"Connect {route.label} for chat.\n{SENDS}")
    if name == "haiku":
        say("This route is billed per token to your Anthropic Console account, separately from Claude Pro.")
        say("Adding the key costs nothing; replies are only possible once that account has billing or credit.")
    else:
        say("Replies count against your ChatGPT plan's limits, which Plus shares with your other apps and Codex.")
    if ask("Continue? [y/N] ").strip().lower() != "y":
        say("Left off. Nothing was sent.")
        return 1
    record = {"connectedAt": datetime.now(timezone.utc).isoformat(), "consent": True}

    if name == "haiku":
        from . import haiku

        key = secret("Paste your Anthropic API key (hidden), or press Enter to skip: ").strip()
        if not key:
            say("No key given. The route stays off.")
            return 1
        try:
            haiku.check_key(key)
        except Exception as error:  # the SDK's own message never includes the key
            say(f"That key did not work ({type(error).__name__}). The route stays off.")
            return 1
        store.save(name, {"apiKey": key})
        record["model"] = haiku.MODEL
    else:
        from . import chatgpt

        try:
            chatgpt.sign_in(store, webbrowser.open, say)
            available = chatgpt.models(chatgpt.access_token(store))
        except Exception as error:
            reason = str(error) if isinstance(error, chatgpt.SignInError) else type(error).__name__
            say(f"Could not connect: {reason}. The route stays off.")
            return 1
        if not available:
            say("Your account lists no usable model. The route stays off.")
            return 1
        say("\nYou're using your ChatGPT plan. Eligible usage in this app uses your ChatGPT plan.")
        say(f"Manage usage: {chatgpt.MANAGE_USAGE}\n")
        for number, model in enumerate(available, 1):
            say(f"  {number}. {model['name']}")
        picked = ask("Which model? A small, fast one suits him best [1]: ").strip() or "1"
        if not picked.isdigit() or not 1 <= int(picked) <= len(available):
            say("Not a number from the list. Run connect again.")
            return 1
        record["model"] = available[int(picked) - 1]["slug"]
    registry.save(name, record)
    switch = "turn on 'Allow paid API use'" if name == "haiku" else "turn 'Strict' off"
    say(f"{route.label} is connected. In Settings choose it under 'Talking to you', and {switch}.")
    return 0


def main(home: Path, action: str, name: str | None, ask=input, say=print) -> int:
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    registry = providers.Registry(home)
    if action == "list":
        for provider in providers.PROVIDERS.values():
            record = registry.load().get(provider.name, {})
            say(f"{provider.name:8} {registry.status(provider):16} making things   {record.get('version', '')}")
        for route in chat.CHATS.values():
            record = registry.load().get(route.name, {})
            say(f"{route.name:8} {chat.status(home, route):16} chat            {record.get('model', '')}")
        return 0
    if name is None:
        say("Name one: claude, codex, gemini (making things) or haiku, chatgpt (chat)")
        return 2
    if name in chat.CHATS:
        if action == "connect" and ask is input and not sys.stdin.isatty():
            say("This asks you questions: run it in a terminal.")
            return 2
        return chat_command(home, action, name, ask, say)
    if action in ("connect", "disconnect"):
        say(f"{name} makes things: use 'claudey providers test {name}' or 'off'.")
        return 2
    provider = providers.PROVIDERS[name]
    if action == "off":
        registry.save(name, None)
        say(f"{provider.label} is off. Nothing further will be sent to it.")
        return 0

    if ask is input and not sys.stdin.isatty():
        say("This asks you two questions: run it in a terminal.")
        return 2
    binary = provider.binary
    if not providers.fingerprint(binary):
        say(f"{binary} is not installed.")
        return 1
    version = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30,
                             env=providers.environment(provider, "")).stdout.strip().splitlines()[0]
    account = providers.account_home(provider)
    say(f"{provider.label}: {binary} ({version})")
    say(f"Account: {account or 'the default sign-in of that program'}")
    subscription, how = providers.sign_in(provider, binary, account)
    say(f"Sign-in: {how}")
    if subscription is False:
        say("Left off. Only a subscription sign-in is used; sign in with the program itself, then try again.")
        return 1
    if subscription is None:
        say("Check yourself that it is signed in with your subscription and not an API key.")
    if provider.caveat:
        say(f"Note: {provider.caveat}")
    say("This sends one real request that counts against your plan. It contains only this:")
    say("  " + providers.prompt_for(SMOKE))
    say("Later jobs send a project's title, subject and colours. Never your messages, memories or files.")
    if ask("Have you turned off extra usage / overage / paid credits for this account? [y/N] ").strip().lower() != "y":
        say("Left off. Turn that off on the provider's website first, so nothing can be charged.")
        return 1
    if ask("Send the test request now? [y/N] ").strip().lower() != "y":
        say("Left off. Nothing was sent.")
        return 1

    started = time.monotonic()
    handle = providers.run(provider, binary, account, SMOKE)
    result = handle.poll()
    while result is None and time.monotonic() - started < TIMEOUT_S:
        time.sleep(0.2)
        result = handle.poll()
    if result is None:
        handle.cancel()
        result = {"status": "failed", "reason": "timeout"}
    seconds = round(time.monotonic() - started, 1)
    if result["status"] != "succeeded":
        registry.save(name, None)
        say(f"Failed after {seconds}s: {result.get('reason')}. The route stays off.")
        return 1
    try:  # the same checks a real painting must pass
        counts = {a["type"]: len(next(iter(ACTION_ARGS[a["type"]].model_validate(a["args"]).model_dump().values())))
                  for a in result["actions"]}
    except ValueError:
        counts = {}
    if not counts:
        registry.save(name, None)
        say("It answered, but with nothing that can be painted. The route stays off.")
        return 1
    say(f"Succeeded in {seconds}s with a usable painting: " + ", ".join(f"{n} {k.split('_')[-1]}" for k, n in counts.items()))
    say(f"\nUsage reported: {json.dumps(result['usage'])}")
    registry.save(name, {"binary": binary, "version": version, "fingerprint": providers.fingerprint(binary),
                         "accountHome": account, "account": providers.account_selection(provider),
                         "qualifiedAt": datetime.now(timezone.utc).isoformat(), "overageConfirmedOff": True,
                         "testSeconds": seconds, "testUsage": result["usage"]})
    say(f"{provider.label} is ready. Choose it under Settings > routes and set the cloud limits.")
    return 0
