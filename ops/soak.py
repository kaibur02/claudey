#!/usr/bin/env python3
"""Endurance run of the installed release against a throwaway world on its own port.

Samples CPU and memory every minute; every half hour a browser visits for two minutes and leaves;
backs up every four hours; kills the daemon once halfway and restarts it. Ends by itself and writes
summary.json. Never touches the real world or port 8787.

    uv run python ops/soak.py OUTPUT_DIR [--hours 24]
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

PORT = 8797
RELEASE = Path.home() / ".local/lib/claudey/current"
CHROMIUM = "/usr/lib/chromium/chromium"


class Daemon:
    def __init__(self, home: Path, log) -> None:
        self.home, self.log = home, log
        self.base = f"http://127.0.0.1:{PORT}"
        self.start()

    def start(self) -> None:
        self.process = subprocess.Popen(
            [str(RELEASE.resolve() / "venv/bin/claudey"), "--home", str(self.home), "--port", str(PORT), "serve"],
            env={**os.environ, "CLAUDEY_STATIC": str(RELEASE.resolve() / "viewer")}, stdout=self.log, stderr=self.log)
        for _ in range(200):
            try:
                urllib.request.urlopen(f"{self.base}/healthz", timeout=1)
                return
            except OSError:
                if self.process.poll() is not None:
                    break
                time.sleep(0.1)
        raise SystemExit("the daemon did not start")

    def api(self, method: str, path: str) -> dict:
        request = urllib.request.Request(self.base + path, method=method, headers={
            "Authorization": f"Bearer {(self.home / 'admin.token').read_text()}",
            "Content-Type": "application/json", "Idempotency-Key": str(time.time_ns())})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def sample(self) -> tuple[float, float]:
        """(CPU seconds used so far, resident MiB)."""
        fields = Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()
        cpu = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
        rss = next(int(line.split()[1]) for line in Path(f"/proc/{self.process.pid}/status").read_text().splitlines()
                   if line.startswith("VmRSS"))
        return cpu, rss / 1024


def visit(daemon: Daemon, seconds: int) -> list[str]:
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROMIUM, args=[
            "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.goto(daemon.base)
        page.get_by_label("Sign-in code").fill(daemon.api("POST", "/v1/auth/launch-code")["code"])
        page.get_by_role("button", name="Come in").click()
        page.wait_for_selector('.scene[data-creature="ready"]', timeout=90_000)
        page.wait_for_timeout(seconds * 1000)
        browser.close()  # abrupt: no goodbye from the page
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--hours", type=float, default=24)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True, mode=0o700)
    home = args.out / "world"
    if home.exists():
        raise SystemExit(f"{home} already exists; use an empty output directory")
    log = open(args.out / "daemon.log", "ab")
    record = open(args.out / "samples.jsonl", "a", buffering=1)
    daemon = Daemon(home, log)
    identity = daemon.api("GET", "/v1/world")["creature"]["id"]
    minutes = int(args.hours * 60)
    started = time.time()
    problems, rows, backups, visits, killed = [], [], 0, 0, False
    last_cpu, _ = daemon.sample()
    last_time = time.monotonic()
    try:
        for minute in range(1, minutes + 1):
            time.sleep(max(0.0, started + minute * 60 - time.time()))
            if daemon.process.poll() is not None:
                problems.append(f"minute {minute}: daemon exited with {daemon.process.returncode}")
                break
            cpu, rss = daemon.sample()
            now = time.monotonic()
            row = {"minute": minute, "cpuPercent": round(100 * (cpu - last_cpu) / (now - last_time), 3),
                   "rssMiB": round(rss, 1), "visited": minute % 30 == 15}
            last_cpu, last_time = cpu, now
            rows.append(row)
            record.write(json.dumps(row) + "\n")
            try:
                if minute % 30 == 15 and minute < minutes:
                    problems += visit(daemon, 120)
                    visits += 1
                if minute % 240 == 60:
                    daemon.api("POST", "/v1/backups")
                    backups += 1
                if minute == minutes // 2:
                    before = daemon.api("GET", "/v1/world")
                    daemon.process.send_signal(signal.SIGKILL)
                    daemon.process.wait()
                    daemon.start()
                    last_cpu, _ = daemon.sample()
                    last_time = time.monotonic()
                    after = daemon.api("GET", "/v1/world")
                    killed = True
                    if after["creature"]["id"] != identity or after["tick"] < before["tick"] - 2000:
                        problems.append(f"after the kill: tick {before['tick']} -> {after['tick']}")
            except Exception as error:  # keep the run going and report it
                problems.append(f"minute {minute}: {type(error).__name__}: {str(error)[:200]}")
        final = daemon.api("GET", "/v1/world")
        works = len(daemon.api("GET", "/v1/artifacts")["artifacts"])
        if final["creature"]["id"] != identity:
            problems.append("identity changed")
    finally:
        daemon.process.terminate()
        daemon.process.wait(timeout=20)

    quiet = [r for r in rows if not r["visited"]]
    first = [r for r in quiet if r["minute"] <= 30]

    def mean(items, key):
        return round(sum(r[key] for r in items) / len(items), 3) if items else None

    summary = {"minutes": len(rows), "visits": visits, "backups": backups, "killedAndRestarted": killed,
               "artifacts": works, "problems": problems,
               "first30": {"cpuPercent": mean(first, "cpuPercent"), "peakRssMiB": max((r["rssMiB"] for r in first), default=None)},
               "unobserved": {"cpuPercent": mean(quiet, "cpuPercent"), "peakRssMiB": max((r["rssMiB"] for r in rows), default=None),
                              "endRssMiB": rows[-1]["rssMiB"] if rows else None}}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
