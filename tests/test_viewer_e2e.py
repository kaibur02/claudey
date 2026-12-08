"""The real daemon and the built viewer in a real browser.

Needs `npm run build` in apps/viewer and a Chromium (CLAUDEY_CHROMIUM, default /usr/lib/chromium/chromium).
Set CLAUDEY_BROWSER=firefox to run against Playwright's Firefox build instead.
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "apps" / "viewer" / "dist"
CHROMIUM = Path(os.environ.get("CLAUDEY_CHROMIUM", "/usr/lib/chromium/chromium"))
BROWSER = os.environ.get("CLAUDEY_BROWSER", "chromium")

pytestmark = pytest.mark.skipif(not (DIST / "index.html").exists() or (BROWSER == "chromium" and not CHROMIUM.exists()),
                                reason="viewer is not built or no browser is available")


class Daemon:
    def __init__(self, home: Path) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.process = subprocess.Popen(
            [sys.executable, "-m", "worldd.cli", "--home", str(home), "--port", str(self.port), "serve", "--seed", "5"],
            env={**os.environ, "CLAUDEY_STATIC": str(DIST)}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"{self.base}/healthz", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        self.token = (home / "admin.token").read_text()

    def api(self, method, path, body=None, headers=None):
        request = urllib.request.Request(
            self.base + path, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                     "Idempotency-Key": str(time.time_ns()), **(headers or {})})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response), response.headers

    def settings(self, patch):
        _, headers = self.api("GET", "/v1/settings")
        self.api("PATCH", "/v1/settings", patch, {"If-Match": headers["ETag"]})


@pytest.fixture(scope="module")
def daemon(tmp_path_factory):
    running = Daemon(tmp_path_factory.mktemp("e2e"))
    running.settings({"activity": {"workStepSec": 3}, "presence": {"greetCooldownSec": 0}})
    yield running
    running.process.terminate()
    running.process.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        if BROWSER == "firefox":
            instance = playwright.firefox.launch()
        else:
            instance = playwright.chromium.launch(executable_path=str(CHROMIUM), args=[
                "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        yield instance
        instance.close()


def sign_in(page, daemon):
    page.goto(daemon.base)
    page.get_by_label("Sign-in code").fill(daemon.api("POST", "/v1/auth/launch-code")[0]["code"])
    page.get_by_role("button", name="Come in").click()


@pytest.fixture(scope="module")
def session(browser, daemon):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    problems = []
    page.on("console", lambda m: m.type == "error" and problems.append(m.text))
    page.on("pageerror", lambda e: problems.append(str(e)))
    sign_in(page, daemon)
    yield context, page, problems
    context.close()


def test_s03_the_rig_loads_and_arrival_is_announced_without_moving_focus(session):
    _, page, _ = session
    page.wait_for_selector('.scene[data-creature="ready"]', timeout=60_000)
    sync_api.expect(page.locator(".cue")).to_contain_text("waves hello")
    assert page.evaluate("document.activeElement.tagName") == "BODY"


def test_s05_a_message_survives_reload_exactly_once(session):
    _, page, _ = session
    page.get_by_label("Message Claudey").fill("hello from the browser")
    page.get_by_role("button", name="Send").click()
    sync_api.expect(page.locator(".bubble.creature").first).to_be_visible(timeout=20_000)
    page.reload()
    sync_api.expect(page.locator(".bubble.owner", has_text="hello from the browser")).to_have_count(1, timeout=20_000)
    sync_api.expect(page.locator(".bubble.owner small")).to_contain_text("answered")


def test_s05_typing_during_a_send_is_not_wiped(session):
    _, page, _ = session
    release = []
    page.route("**/v1/messages", lambda route: release.append(route) if route.request.method == "POST" else route.continue_())
    box = page.get_by_label("Message Claudey")
    box.fill("first thought")
    page.get_by_role("button", name="Send").click()
    box.fill("second thought")
    release[0].continue_()
    sync_api.expect(page.locator(".bubble.owner", has_text="first thought")).to_have_count(1, timeout=20_000)
    sync_api.expect(box).to_have_value("second thought")
    page.unroute("**/v1/messages")
    box.fill("")


def test_s04_work_appears_in_the_gallery_and_downloads(session):
    _, page, _ = session
    page.get_by_role("button", name="Gallery").click()
    sync_api.expect(page.locator(".gallery figure").first).to_be_visible(timeout=240_000)  # he may take a 90 s nap before his first project
    finished = page.locator(".gallery figure", has_not_text="(in progress)")  # a page just opened is still blank
    sync_api.expect(finished.first).to_be_visible(timeout=240_000)
    finished.first.locator(".thumb").click()
    with page.expect_download() as download:
        page.locator("dialog a", has_text="Save").last.click()
    assert Path(download.value.path()).stat().st_size > 0
    page.get_by_role("button", name="Close").click()


def test_the_sound_menu_changes_music_and_switches_track(session, daemon):
    _, page, _ = session
    display = lambda: daemon.api("GET", "/v1/settings")[0]["settings"]["display"]
    page.get_by_role("button", name="Sound", exact=True).click()
    menu = page.get_by_role("group", name="Sound")
    sync_api.expect(menu).to_contain_text("Morning window")
    menu.get_by_role("button", name="Switch track").click()
    sync_api.expect(menu).to_contain_text("Rainy afternoon")
    menu.get_by_label("Music volume").press("ArrowRight")
    menu.get_by_label("His sounds", exact=True).uncheck()
    menu.get_by_label("Music", exact=True).uncheck()
    sync_api.expect(page.get_by_role("button", name="Sound", exact=True)).to_have_text("🔇")
    page.wait_for_timeout(1500)  # the changes are saved one after another
    assert display()["musicVolume"] == 35 and display()["musicTrack"] == "rainy-afternoon"
    menu.get_by_label("Music", exact=True).check()
    menu.get_by_label("His sounds", exact=True).check()
    page.keyboard.press("Escape")
    sync_api.expect(menu).to_have_count(0)


def test_the_wait_between_projects_takes_a_number_or_a_range(session, daemon):
    _, page, _ = session
    page.get_by_role("button", name="Settings").click()
    box, save = page.get_by_label("Minutes between projects"), page.get_by_role("button", name="Save changes")
    box.fill("45-")  # half typed: kept as typed, and not saveable
    sync_api.expect(box).to_have_value("45-")
    sync_api.expect(save).to_be_disabled()
    for typed, shown, wait in (("45 - 85", "45-85", (2700, 5100)), ("15", "15", (900, 0))):
        box.fill(typed)
        save.click()
        sync_api.expect(box).to_have_value(shown)
        sync_api.expect(save).to_be_disabled()
        activity = daemon.api("GET", "/v1/settings")[0]["settings"]["activity"]
        assert (activity["goalIntervalSec"], activity["goalIntervalMaxSec"]) == wait
    page.get_by_role("button", name="Settings").click()  # close it again for the next test


def test_intense_feelings_are_unlocked_by_their_tickbox(session, daemon):
    _, page, _ = session
    page.get_by_role("button", name="Settings").click()
    box = page.get_by_label("Intense feelings (just for fun)")
    sync_api.expect(box).not_to_be_checked()
    sync_api.expect(page.get_by_label("Anger", exact=True)).to_have_count(0)
    assert not violations(page)
    box.check()
    anger = page.get_by_label("Anger", exact=True)
    anger.press("End")
    sync_api.expect(anger).to_have_attribute("aria-valuetext", "overwhelming")
    assert not violations(page)
    if os.environ.get("CLAUDEY_SHOTS"):
        page.screenshot(path=f"{os.environ['CLAUDEY_SHOTS']}/mood.png")
    page.get_by_role("button", name="Save changes").click()
    sync_api.expect(page.get_by_text("Saved. It applies")).to_be_visible()
    personality = daemon.api("GET", "/v1/settings")[0]["settings"]["personality"]
    assert personality["intense"] and personality["feelings"]["anger"] == 1
    anger.press("Home")
    box.uncheck()
    page.get_by_role("button", name="Save changes").click()
    sync_api.expect(page.get_by_role("button", name="Save changes")).to_be_disabled()
    page.get_by_role("button", name="Settings").click()


def test_s06_settings_change_applies_live_and_stale_edits_are_reported(session, daemon):
    _, page, _ = session
    page.get_by_role("button", name="Settings").click()
    page.get_by_role("button", name="Creative").click()
    sync_api.expect(page.get_by_text("It applies from his next decision")).to_be_visible()
    assert daemon.api("GET", "/v1/settings")[0]["settings"]["profile"] == "Creative"
    page.get_by_label("Minutes between greetings").fill("7")
    daemon.settings({"personality": {"calm": 0.9}})  # another viewer saves first
    page.get_by_role("button", name="Save changes").click()
    sync_api.expect(page.get_by_text("changed somewhere else")).to_be_visible()
    daemon.settings({"presence": {"greetCooldownSec": 0}})


def test_s08_pause_stop_and_reset_from_the_viewer(session, daemon):
    _, page, _ = session
    page.get_by_role("button", name="Pause").click()
    sync_api.expect(page.locator(".mode")).to_have_text("paused")
    page.get_by_role("button", name="Resume").click()
    page.get_by_role("button", name="Stop", exact=True).click()
    sync_api.expect(page.locator(".mode")).to_have_text("stopped")
    assert daemon.api("GET", "/v1/world")[0]["mode"] == "stopped"
    page.get_by_role("button", name="Reset stop").click()
    sync_api.expect(page.locator(".mode")).to_have_text("paused")
    page.get_by_role("button", name="Resume").click()


def test_s09_a_memory_can_be_forgotten(session, daemon):
    _, page, _ = session
    page.get_by_role("button", name="Memories").click()
    row = page.locator(".list li", has_text="hello from the browser")
    row.get_by_role("button", name="Forget").click()
    row.get_by_role("button", name="Really forget").click()
    sync_api.expect(row).to_have_count(0)
    assert not daemon.api("GET", "/v1/memories?q=browser")[0]["memories"]


def test_s10_no_content_security_or_script_errors(session):
    _, _, problems = session
    relevant = [p for p in problems if "412" not in p]  # the deliberate stale save above
    assert relevant == []


@pytest.fixture
def quiet_daemon(tmp_path):
    """A world nobody else is looking at, so the next visit is a real arrival."""
    running = Daemon(tmp_path / "quiet")
    yield running
    running.process.terminate()
    running.process.wait(timeout=10)


@pytest.fixture
def make_context(browser):
    contexts = []

    def make(**options):
        contexts.append(browser.new_context(**options))
        return contexts[-1]

    yield make
    for context in contexts:
        context.close()


def test_reduced_motion_keeps_the_cues(make_context, quiet_daemon):
    page = make_context(reduced_motion="reduce").new_page()
    sign_in(page, quiet_daemon)
    sync_api.expect(page.locator(".cue")).to_contain_text("waves hello", timeout=30_000)
    page.wait_for_selector('.scene[data-creature="ready"]', timeout=60_000)


def test_without_webgl_the_controls_still_work(make_context, quiet_daemon):
    context = make_context()
    context.add_init_script("HTMLCanvasElement.prototype.getContext = (function (real) { return function (kind, ...rest) {"
                            " return String(kind).startsWith('webgl') ? null : real.call(this, kind, ...rest); }; })"
                            "(HTMLCanvasElement.prototype.getContext);")
    page = context.new_page()
    sign_in(page, quiet_daemon)
    sync_api.expect(page.locator(".no-webgl h2")).to_contain_text("Claudey is", timeout=30_000)
    sync_api.expect(page.get_by_role("button", name="Stop", exact=True)).to_be_visible()
    sync_api.expect(page.get_by_label("Message Claudey")).to_be_visible()


def test_hidden_tabs_release_presence(session, daemon):
    _, page, _ = session
    page.bring_to_front()
    deadline = time.time() + 20
    while not daemon.api("GET", "/v1/world")[0]["observed"] and time.time() < deadline:
        time.sleep(0.5)
    assert daemon.api("GET", "/v1/world")[0]["observed"]
    page.evaluate("""() => {
      Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    deadline = time.time() + 20
    while daemon.api("GET", "/v1/world")[0]["observed"] and time.time() < deadline:
        time.sleep(0.5)
    assert not daemon.api("GET", "/v1/world")[0]["observed"]


AXE = ROOT / "apps" / "viewer" / "node_modules" / "axe-core" / "axe.min.js"


def violations(page) -> list[str]:
    """Serious WCAG 2 A/AA problems on what is showing now."""
    page.evaluate(AXE.read_text())
    found = page.evaluate("""async () => (await axe.run(document, {
        runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']}})).violations
        .map(v => ({id: v.id, nodes: v.nodes.slice(0, 3).map(n => n.target.join(' '))}))""")
    return [f"{v['id']}: {v['nodes']}" for v in found]


def test_accessibility_of_every_screen(browser, daemon):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.goto(daemon.base)
    sync_api.expect(page.get_by_label("Sign-in code")).to_be_visible()
    problems = {"sign in": violations(page)}
    sign_in(page, daemon)
    page.get_by_label("Message Claudey").fill("Can you paint me a sunset please")
    page.get_by_role("button", name="Send").click()
    sync_api.expect(page.locator(".bubble.creature").first).to_be_visible(timeout=20_000)
    problems["inbox"] = violations(page)
    for tab in ("Gallery", "Home", "Memories", "Activity"):
        page.get_by_role("button", name=tab, exact=True).click()
        page.wait_for_timeout(700)
        problems[tab.lower()] = violations(page)
    page.get_by_role("button", name="Settings").click()
    sync_api.expect(page.get_by_label("Talking to you")).to_be_attached()
    for group in page.locator("details").all():
        if group.get_attribute("open") is None:
            group.locator("summary").click()
    problems["settings"] = violations(page)
    context.close()
    assert {screen: found for screen, found in problems.items() if found} == {}


BUILT = """<!doctype html><body><canvas id="c"></canvas><p id="out">starting</p><script type="module">
import * as THREE from 'three';
const renderer = new THREE.WebGLRenderer({canvas: document.getElementById('c')});
renderer.render(new THREE.Scene(), new THREE.PerspectiveCamera());
const report = ["drawn", typeof THREE.OrbitControls];
try { parent.document.title; report.push("PARENT-REACHED"); } catch (e) { report.push("parent-blocked"); }
try { document.cookie; report.push("COOKIE-REACHED"); } catch (e) { report.push("cookie-blocked"); }
try { await fetch("/v1/world"); report.push("NETWORK-REACHED"); } catch (e) { report.push("network-blocked"); }
report.push(typeof RTCPeerConnection);
document.getElementById('out').textContent = report.join(" ");
</script></body>"""


def test_a_built_page_runs_walled_off(browser, tmp_path):
    from worldd import webapp
    from worldd.world import World

    first = Daemon(tmp_path)  # creates the data folder
    first.process.terminate()
    first.process.wait(timeout=10)
    world = World(tmp_path)
    world.tools.apply({"type": "computer.new", "actionId": "e2e:1", "args": {"title": "Wall Test", "html": webapp.tidy(BUILT)}})
    world.close()
    daemon = Daemon(tmp_path)
    context = browser.new_context(viewport={"width": 1200, "height": 800})
    try:
        page = context.new_page()
        sign_in(page, daemon)
        page.get_by_role("button", name="Gallery").click()
        page.get_by_role("button", name="Open Wall Test").click()
        out = page.frame_locator("iframe.app-frame").locator("#out")
        sync_api.expect(out).to_have_text(
            "drawn function parent-blocked cookie-blocked network-blocked undefined", timeout=30_000)
    finally:
        context.close()
        daemon.process.terminate()
        daemon.process.wait(timeout=10)


def test_talking_fills_the_box_and_replies_chatter(browser, tmp_path):
    """Chromium's fake microphone plays a recording; the real daemon and Voxtype turn it into words."""
    from worldd import speech

    model = Path.home() / ".local/share/claudey/models" / speech.MODEL
    if BROWSER != "chromium" or not (model.is_file() and speech.program()):
        pytest.skip("needs Chromium's fake microphone, Voxtype and the speech model")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / speech.MODEL).symlink_to(model)
    daemon = Daemon(tmp_path)
    daemon.settings({"display": {"music": False}})  # only his chatter is counted below
    clip = ROOT / "tests" / "fixtures" / "jfk.wav"
    try:
        # A second browser from the same Playwright, with a fake microphone that plays the clip.
        talker = browser.browser_type.launch(executable_path=str(CHROMIUM), args=[
            "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={clip}"])
        try:
            page = talker.new_page()
            page.add_init_script("""window.__tones = 0;
                const start = OscillatorNode.prototype.start;
                OscillatorNode.prototype.start = function (...a) { if (this.type === 'sawtooth') window.__tones++; return start.apply(this, a); };""")
            problems = []
            page.on("pageerror", lambda e: problems.append(str(e)))
            sign_in(page, daemon)
            mic = page.get_by_role("button", name="Talk to Claudey")
            mic.click()  # a tap starts, the next tap finishes
            page.wait_for_timeout(6000)
            page.get_by_role("button", name="Finish talking").click()
            box = page.get_by_label("Message Claudey")
            sync_api.expect(box).to_have_value(re.compile("fellow Americans", re.I), timeout=60_000)
            assert page.evaluate("window.__tones") == 0
            page.get_by_role("button", name="Send").click()
            sync_api.expect(page.locator(".bubble.creature").last).to_be_visible(timeout=30_000)
            page.wait_for_function("window.__tones > 3", timeout=15_000)
            sync_api.expect(page.locator(".unsaid")).to_have_count(0, timeout=15_000)
            assert not problems
        finally:
            talker.close()
    finally:
        daemon.process.terminate()
        daemon.process.wait(timeout=10)


def seeded_home(tmp_path):
    from worldd import decor, room
    from worldd.world import World

    first = Daemon(tmp_path)
    first.process.terminate()
    first.process.wait(timeout=10)
    world = World(tmp_path)
    doc, changes, _ = decor.propose(world.map_doc, [
        {"op": "room", "wall": "#B9D3BC", "floor": "#E7C9A9"}, {"op": "recolor", "id": "rug-1", "color": "#6C8CD5"},
        {"op": "new_item", "at": [0.3, 1.9], "item": {"name": "Cat bed", "parts": [
            {"shape": "cylinder", "size": [0.55, 0.14, 0.55], "at": [0, 0.07, 0], "color": "#E48BA0"},
            {"shape": "sphere", "size": [0.34, 0.22, 0.28], "at": [0, 0.2, 0], "color": "#FFB45E"}]}}], 0.3)
    with world.store.write() as tx:
        tx.execute("INSERT INTO arrangements VALUES('h_e2e','Cat Corner',?,?,'proposed',0,?,NULL)",
                   (room.dumps(doc), json.dumps(changes), world.clock.iso()))
    world.close()
    return Daemon(tmp_path)


def test_a_room_idea_is_previewed_applied_and_reverted(browser, tmp_path):
    daemon = seeded_home(tmp_path)
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = context.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        sign_in(page, daemon)
        page.get_by_role("button", name="Home", exact=True).click()
        sync_api.expect(page.locator(".rooms figure img")).to_have_count(2, timeout=30_000)
        page.screenshot(path=os.environ.get("CLAUDEY_SHOT", str(tmp_path / "home.png")))
        idea = page.locator(".rooms figure", has_text="Cat Corner")
        idea.get_by_role("button", name="Use this").click()
        sync_api.expect(idea.locator(".tag", has_text="In use")).to_be_visible(timeout=15_000)
        page.locator(".rooms figure", has_text="Original room").get_by_role("button", name="Use this").click()
        sync_api.expect(idea.get_by_role("button", name="Archive")).to_be_visible(timeout=15_000)
        idea.get_by_role("button", name="Archive").click()
        sync_api.expect(page.locator(".rooms figure", has_text="Cat Corner")).to_have_count(0, timeout=30_000)  # slow on a busy machine
        page.get_by_label("Show").select_option("archived")
        page.get_by_role("button", name="Bring back").click()
        assert not problems
    finally:
        context.close()
        daemon.process.terminate()
        daemon.process.wait(timeout=10)


def made_home(tmp_path):
    """A world in which he has already painted and written more than once."""
    from conftest import run_until
    from worldd.clock import FakeClock
    from worldd.world import World

    clock = FakeClock()
    world = World(tmp_path, clock, seed=5)
    count = lambda kind: sum(a["kind"] == kind and not a["inProgress"] and a["visibility"] == "shared" for a in world.artifacts())
    run_until(world, lambda: count("drawing") >= 2 and count("note") >= 2, limit=200_000, step=5)
    world.close()
    return Daemon(tmp_path)


def test_the_easel_and_computer_open_a_shelf_of_past_work(browser, tmp_path):
    daemon = made_home(tmp_path)
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        page = context.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        sign_in(page, daemon)
        page.wait_for_selector('.scene[data-creature="ready"]', timeout=60_000)
        wall = daemon.api("GET", "/v1/world")[0]["wallArt"]
        for spot, shelf, kinds in (("easel", "His paintings", {"drawing"}), ("desk", "Made on his computer", {"note", "app"}),
                                   ("wall", "His paintings", {"drawing"})):
            x, y = json.loads(page.locator(".scene").get_attribute("data-spots"))[spot]
            page.mouse.move(640, 10)
            page.locator(".scene canvas").click(position={"x": x, "y": y})
            row = page.get_by_role("group", name=shelf)
            sync_api.expect(row).to_be_visible(timeout=30_000)
            items = row.get_by_role("button")
            assert items.count() >= max(2, sum(a["kind"] in kinds for a in daemon.api("GET", "/v1/artifacts")[0]["artifacts"]) - 1)
            sync_api.expect(row.locator("[aria-current]")).to_have_count(1)
            items.last.click()
            sync_api.expect(items.last).to_have_attribute("aria-current", "true")
            sync_api.expect(page.locator("dialog h2")).to_have_text(items.last.locator(".name").inner_text())
            assert not violations(page), spot
            if os.environ.get("CLAUDEY_SHOTS"):
                items.first.click()
                page.wait_for_timeout(800)
                page.screenshot(path=f"{os.environ['CLAUDEY_SHOTS']}/{spot}.png")
                page.set_viewport_size({"width": 390, "height": 760})
                page.screenshot(path=f"{os.environ['CLAUDEY_SHOTS']}/{spot}-phone.png")
                page.set_viewport_size({"width": 1280, "height": 800})
            page.get_by_role("button", name="Close").click()
            sync_api.expect(page.locator("dialog")).to_have_count(0)
        assert daemon.api("GET", "/v1/world")[0]["wallArt"] == wall  # looking back never rehangs the frame
        page.get_by_role("button", name="Sound", exact=True).click()
        if os.environ.get("CLAUDEY_SHOTS"):
            page.screenshot(path=f"{os.environ['CLAUDEY_SHOTS']}/sound.png")
        sync_api.expect(page.get_by_role("group", name="Sound")).to_contain_text("Morning window")
        assert not violations(page)
        assert not problems
    finally:
        context.close()
        daemon.process.terminate()
        daemon.process.wait(timeout=10)
