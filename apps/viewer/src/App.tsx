import { speak, voiceOf } from "./babble";
import { Home } from "./ui/Home";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  checkSession, get, getText, loadSettings, mutate, setSignedOutHandler,
  type CreaturePose, type GalleryItem, type Message, type SettingsDoc, type Snapshot, type WorldEvent,
} from "./api";
import { connectLive } from "./live";
import { Scene } from "./scene/Scene";
import type { Spot } from "./scene/room";
import { Activity } from "./ui/Activity";
import { Gallery, Viewer } from "./ui/Gallery";
import { Inbox } from "./ui/Inbox";
import { Memories } from "./ui/Memories";
import { SettingsPanel } from "./ui/SettingsPanel";
import { SignIn } from "./ui/SignIn";
import { SoundMenu } from "./ui/SoundMenu";
import { soundTick, type Playlist } from "./sound";

type Tab = "inbox" | "gallery" | "home" | "memories" | "activity" | "settings";
const TABS: [Tab, string][] = [["inbox", "Inbox"], ["gallery", "Gallery"], ["home", "Home"], ["memories", "Memories"], ["activity", "Activity"]];

function useReducedMotion(preference: "system" | "on" | "off") {
  const [system, setSystem] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    const query = matchMedia("(prefers-reduced-motion: reduce)");
    const listen = () => setSystem(query.matches);
    query.addEventListener("change", listen);
    return () => query.removeEventListener("change", listen);
  }, []);
  return preference === "system" ? system : preference === "on";
}

export function App() {
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  useEffect(() => {
    setSignedOutHandler(() => setSignedIn(false));
    checkSession().then(setSignedIn, () => setSignedIn(false));
  }, []);
  if (signedIn === null) return <main className="signin"><p>Looking for his room…</p></main>;
  if (!signedIn) return <SignIn onDone={() => setSignedIn(true)} />;
  return <World />;
}

function World() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [artifacts, setArtifacts] = useState<GalleryItem[]>([]);
  const [settings, setSettings] = useState<SettingsDoc | null>(null);
  const [connected, setConnected] = useState(false);
  const [playlist, setPlaylist] = useState<Playlist | null>(null);
  const [tab, setTab] = useState<Tab>("inbox");
  const [open, setOpen] = useState<{ id: string; shelf?: "easel" | "desk" } | null>(null);
  const [cue, setCue] = useState("");
  const [screenText, setScreenText] = useState("");
  const [version, setVersion] = useState(0);
  const pose = useRef<CreaturePose | null>(null);
  const cursor = useRef({ epoch: "", seq: 0 });
  const loadedVersion = useRef("");
  const [speaking, setSpeaking] = useState<{ id: string; shown: number } | null>(null);
  const heard = useRef<Set<string> | null>(null);
  const stopSpeaking = useRef(() => {});
  const timer = useRef(0);

  const refresh = useCallback(async () => {
    const [world, inbox, gallery, config] = await Promise.all([
      get<Snapshot>("/v1/world"), get<{ messages: Message[] }>("/v1/messages?limit=100"),
      get<{ artifacts: GalleryItem[] }>("/v1/artifacts"), loadSettings(),
    ]);
    cursor.current = { epoch: world.epoch, seq: world.seq };
    pose.current = world.pose;
    setSnapshot(world);
    setMessages(inbox.messages);
    setArtifacts(gallery.artifacts);
    setSettings(config);
    loadedVersion.current ||= config.version;
    setVersion((v) => v + 1);
  }, []);

  useEffect(() => {
    let stop = () => {};
    let cancelled = false;
    void refresh().then(() => {
      if (cancelled) return;
      stop = connectLive({
        cursor: () => cursor.current,
        pose: (next) => { pose.current = next; },
        connection: setConnected,
        resync: refresh,
        events: (events: WorldEvent[]) => {
          cursor.current.seq = events[events.length - 1].seq;
          const arrival = events.find((e) => e.type === "visit.arrived");
          if (arrival?.data.text) setCue(String(arrival.data.text));
          clearTimeout(timer.current);
          timer.current = window.setTimeout(() => void refresh(), 250);
        },
      });
    });
    return () => { cancelled = true; stop(); };
  }, [refresh]);

  useEffect(() => {
    if (!cue) return;
    const id = setTimeout(() => setCue(""), 6000);
    return () => clearTimeout(id);
  }, [cue]);

  const project = snapshot?.project;
  const note = project?.tool === "notebook" ? artifacts.find((a) => a.id === project.artifactId) : undefined;
  const noteKey = note ? `${note.id}:${note.revision}:${note.visibility}` : "";
  const showDiary = settings?.settings.display.showDiary ?? false;
  useEffect(() => {
    if (!note) setScreenText("");
    else if (note.visibility === "private" && !showDiary) setScreenText("dear diary…\n(private)");
    else void getText(`/v1/artifacts/${note.id}/preview?revision=${note.revision}`).then(setScreenText);
  }, [noteKey, showDiary]);

  const loadMusic = useCallback(() => void get<Playlist>("/v1/music").then(setPlaylist), []);
  useEffect(loadMusic, [loadMusic]);
  const trackId = playlist?.tracks.find((t) => t.id === settings?.settings.display.musicTrack)?.id ?? playlist?.tracks[0]?.id ?? "";
  const house = useRef({ snapshot, settings, playlist, trackId });
  house.current = { snapshot, settings, playlist, trackId };
  useEffect(() => {
    const tick = () => {
      const { snapshot: world, settings: doc, playlist: list, trackId: id } = house.current;
      if (!world || !doc) return;
      const { display } = doc.settings;
      soundTick({
        pose: pose.current, awake: world.mode === "running", sounds: display.sound, volume: display.volume,
        track: display.music ? list?.tracks.find((t) => t.id === id) ?? null : null, musicVolume: display.musicVolume,
      });
    };
    const every = setInterval(tick, 80);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(every); document.removeEventListener("visibilitychange", tick); };
  }, []);

  // Shown at once; saved one at a time, so quick changes do not trip over each other.
  const saving = useRef(Promise.resolve());
  const changeSound = (display: Partial<SettingsDoc["settings"]["display"]>) => {
    setSettings((doc) => doc && { ...doc, settings: { ...doc.settings, display: { ...doc.settings.display, ...display } } });
    saving.current = saving.current.then(loadSettings)
      .then((doc) => mutate("PATCH", "/v1/settings", { display }, { "If-Match": doc.etag })).then(refresh, refresh)
      .catch(() => {}); // a dropped connection must not stop later changes being saved
  };

  const reducedMotion = useReducedMotion(settings?.settings.display.reducedMotion ?? "system");

  // He chatters through replies that arrive while you are here, never through the history.
  useEffect(() => {
    if (!version || !settings) return;
    const mine = messages.filter((m) => m.role === "creature");
    const fresh = heard.current ? mine.filter((m) => !heard.current!.has(m.id)) : [];
    heard.current = new Set(mine.map((m) => m.id));
    const latest = fresh[fresh.length - 1];
    if (!latest || document.visibilityState !== "visible") return;
    const { display } = settings.settings;
    stopSpeaking.current();
    stopSpeaking.current = speak(latest.body, voiceOf(display.character), pose.current?.expression ?? "content",
      display.sound ? display.volume : 0,
      (shown) => setSpeaking(reducedMotion || shown >= latest.body.length ? null : { id: latest.id, shown }));
    if (!reducedMotion) setSpeaking({ id: latest.id, shown: 0 });
  }, [version, messages]);

  if (!snapshot || !settings) return <main className="signin"><p>Opening the door…</p></main>;

  const name = snapshot.creature.name;
  const mode = snapshot.mode;
  const unread = messages.filter((m) => m.role === "creature" && !m.readAt).length;
  const setMode = (command: "pause" | "resume" | "reset_stop") => void mutate("POST", "/v1/world/mode", { mode: command }).then(refresh);
  const image = (id: string | null, revision: number) => (id && revision ? `/v1/artifacts/${id}/preview?revision=${revision}` : null);
  const opened = artifacts.find((a) => a.id === open?.id);
  // The list is newest first. Drawings come from his easel; writing and games from his computer.
  const paintings = artifacts.filter((a) => a.kind === "drawing");
  const computer = artifacts.filter((a) => a.kind !== "drawing");
  const shelf = open?.shelf && {
    label: open.shelf === "easel" ? "His paintings" : "Made on his computer",
    items: open.shelf === "easel" ? paintings : computer,
    onPick: (id: string) => setOpen({ id, shelf: open.shelf }),
  };
  const show = (id: string) => setOpen({ id });

  const inspect = (spot: Spot) => {
    // A blank canvas or an idle screen still opens on the newest thing, skipping a closed diary.
    const painting = (spot === "wall" ? snapshot.wallArt : snapshot.easelArt) ?? (spot === "easel" ? paintings[0]?.id : null);
    const made = computer.find((a) => a.id === project?.artifactId)
      ?? computer.find((a) => showDiary || a.visibility !== "private") ?? computer[0];
    if ((spot === "easel" || spot === "wall") && painting) setOpen({ id: painting, shelf: "easel" });
    else if (spot === "desk" && made) setOpen({ id: made.id, shelf: "desk" });
    else setCue({
      creature: `${name} is ${snapshot.status}. Energy ${Math.round(snapshot.energy * 100)}%.`,
      easel: "His easel. A fresh canvas is waiting.", wall: "An empty frame, waiting for a finished painting.",
      desk: "His little computer. Nothing made on it yet.", window: "The window. The sky follows your clock.",
      cushion: "His favourite cushion for naps.", shelf: "A shelf of tiny books he likes to browse.",
    }[spot] ?? "");
  };

  const summary = (
    <div>
      <h2>{name} is {snapshot.status}</h2>
      {project && <p>“{project.title}”: step {project.cursor} of {project.steps}</p>}
    </div>
  );

  return (
    <div className="app">
      <main className="stage">
        <Scene pose={pose} map={snapshot.room} character={settings.settings.display.character} easel={image(snapshot.easelArt, snapshot.easelRevision)} wall={image(snapshot.wallArt, snapshot.wallRevision)}
          screenText={screenText} quality={settings.settings.display.quality} reducedMotion={reducedMotion}
          onInspect={inspect} fallback={summary} />
        <header className="hud">
          <div className="card">
            <h1>{name} <span className={`mode ${mode}`}>{mode === "running" ? "awake" : mode}</span></h1>
            <p>{mode === "running" ? snapshot.status : mode === "paused" ? "frozen until you resume" : "stopped by the emergency stop"}</p>
            {project && mode === "running" && (
              <progress aria-label={`Progress on ${project.title}`} max={project.steps} value={project.cursor} />
            )}
          </div>
          <div className="controls">
            {mode === "running" && <button onClick={() => setMode("pause")}>Pause</button>}
            {mode === "paused" && <button className="primary" onClick={() => setMode("resume")}>Resume</button>}
            {mode === "stopped"
              ? <button onClick={() => setMode("reset_stop")}>Reset stop</button>
              : <button className="danger" onClick={() => void mutate("POST", "/v1/world/stop").then(refresh)}>Stop</button>}
            <SoundMenu display={settings.settings.display} playlist={playlist} trackId={trackId} onOpen={loadMusic}
              onChange={changeSound} />
            <button aria-label="Settings" aria-pressed={tab === "settings"} onClick={() => setTab(tab === "settings" ? "inbox" : "settings")}>⚙</button>
          </div>
        </header>
        <div className="cue" role="status" aria-live="polite">{cue && <span>{cue}</span>}</div>
        {!connected && <div className="banner">Reconnecting to his world…</div>}
        {loadedVersion.current !== settings.version && (
          <div className="banner">He has been updated. <button onClick={() => location.reload()}>Reload</button></div>
        )}
        {snapshot.degraded && <div className="banner">Read-only: the disk is nearly full. Free some space to let him carry on.</div>}
      </main>
      <aside>
        <nav>
          {TABS.map(([id, label]) => (
            <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>
              {label}{id === "inbox" && unread > 0 && tab !== "inbox" && <b className="badge">{unread}</b>}
            </button>
          ))}
        </nav>
        {tab === "inbox" && <Inbox chat={settings.chat} voice={settings.voice.available} speaking={speaking} requests={snapshot.requests} messages={messages} artifacts={artifacts} name={name} onOpen={(id) => (id.startsWith("h_") ? setTab("home") : show(id))} onChanged={() => void refresh()} />}
        {tab === "home" && <Home version={version} name={name} character={settings.settings.display.character}
          onLook={(id) => void mutate("PATCH", "/v1/settings", { display: { character: id } }, { "If-Match": settings.etag }).then(refresh, refresh)} />}
        {tab === "gallery" && <Gallery artifacts={artifacts} showDiary={showDiary} onOpen={show} />}
        {tab === "memories" && <Memories version={version} />}
        {tab === "activity" && <Activity version={version} />}
        {tab === "settings" && <SettingsPanel doc={settings} onChanged={() => void refresh()} />}
      </aside>
      {opened && <Viewer artifact={opened} showDiary={showDiary} shelf={shelf || undefined} onClose={() => setOpen(null)} />}
    </div>
  );
}
