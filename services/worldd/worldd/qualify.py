"""`claudey providers`: the owner's consent and one real test job before a route may be used."""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from . import providers

TIMEOUT_S = 90
SMOKE = {"schemaVersion": 1, "role": "creative_design", "deadlineMs": TIMEOUT_S * 1000,
         "context": {"tool": "notebook", "title": "Morning light", "kind": "a small poem"}}


def main(home: Path, action: str, name: str | None, ask=input, say=print) -> int:
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    registry = providers.Registry(home)
    if action == "list":
        for provider in providers.PROVIDERS.values():
            record = registry.load().get(provider.name, {})
            say(f"{provider.name:8} {registry.status(provider):16} {record.get('version', '')}")
        return 0
    if name is None:
        say("Name a provider: claude, codex or gemini")
        return 2
    provider = providers.PROVIDERS[name]
    if action == "off":
        registry.save(name, None)
        say(f"{provider.label} is off. Nothing further will be sent to it.")
        return 0

    binary = provider.binary
    if not providers.fingerprint(binary):
        say(f"{binary} is not installed.")
        return 1
    version = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30,
                             env=providers.environment(provider, "")).stdout.strip().splitlines()[0]
    account = providers.account_home(provider)
    say(f"{provider.label}: {binary} ({version})")
    say(f"Account: {account or 'the default sign-in of that program'}")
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
    say(f"Succeeded in {seconds}s. It wrote:\n")
    say(result["actions"][0]["args"]["text"])
    say(f"\nUsage reported: {json.dumps(result['usage'])}")
    registry.save(name, {"binary": binary, "version": version, "fingerprint": providers.fingerprint(binary),
                         "accountHome": account, "account": providers.account_selection(provider),
                         "qualifiedAt": datetime.now(timezone.utc).isoformat(), "overageConfirmedOff": True,
                         "testSeconds": seconds, "testUsage": result["usage"]})
    say(f"{provider.label} is ready. Choose it under Settings > routes and set the cloud limits.")
    return 0
