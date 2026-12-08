import { useEffect, useState } from "react";
import { ApiError, mutate, type Settings, type SettingsDoc } from "../api";
import { CHARACTERS } from "../scene/creature";

type Draft = Settings;
const PROFILES = ["Offline", "Eco", "Balanced", "Creative", "Sleep", "Custom"] as const;
const PROFILE_HELP: Record<string, string> = {
  Offline: "No outside services, normal pace.", Eco: "Fewer wake-ups, simpler graphics.", Balanced: "A new idea about every 15 minutes.",
  Creative: "Busy: a new idea every few minutes.", Sleep: "Mostly resting.", Custom: "Your own mix.",
};
const ROLES = { planning: "Choosing what to do", dialogue: "Talking to you", reflection: "Looking back", creative_design: "Making things" } as const;

/** "15" is a fixed wait, "45-85" a random one between the two. Minutes in, seconds out. */
function readWait(text: string): { goalIntervalSec: number; goalIntervalMaxSec: number } | null {
  const match = /^\s*(\d{1,4})\s*(?:(?:-|–|—|to)\s*(\d{1,4})\s*)?$/i.exec(text);
  if (!match) return null;
  const low = Number(match[1]), high = Number(match[2] ?? match[1]);
  if (low < 1 || high > 1440 || low > high) return null;
  return { goalIntervalSec: low * 60, goalIntervalMaxSec: high > low ? high * 60 : 0 };
}
const showWait = ({ goalIntervalSec: low, goalIntervalMaxSec: high }: Settings["activity"]) =>
  `${Math.round(low / 60)}${high ? `-${Math.round(high / 60)}` : ""}`;

/** Only the fields that changed, so the profile's own defaults still apply. */
function difference(before: any, after: any): any {
  const out: Record<string, unknown> = {};
  for (const key of Object.keys(after)) {
    if (typeof after[key] === "object") {
      const inner = difference(before[key], after[key]);
      if (Object.keys(inner).length) out[key] = inner;
    } else if (after[key] !== before[key]) out[key] = after[key];
  }
  return out;
}

// Each slider has five stops; the words say which one you are on.
const TRAITS: [string, string, string[]][] = [
  ["curiosity", "Curious", ["homebody", "a little", "curious", "very", "full of wonder"]],
  ["playfulness", "Playful", ["earnest", "reserved", "lightly", "playful", "very"]],
  ["calm", "Calm", ["lively", "fairly lively", "even", "calm", "very calm"]],
  ["sociability", "Likes sharing", ["private", "shy", "sometimes", "keen", "eager"]],
  ["cheerfulness", "Cheerfulness", ["wistful", "subdued", "content", "cheerful", "sunny"]],
  ["cheekiness", "Cheekiness", ["sweet", "gentle", "a little", "cheeky", "sassy"]],
  ["chattiness", "Chattiness", ["few words", "brief", "normal", "chatty", "very chatty"]],
  ["moodiness", "Moodiness", ["steady", "mostly steady", "some", "moody", "up and down"]],
];
const FEELINGS: [string, string][] = [["joy", "Joy"], ["sadness", "Sadness"], ["anger", "Anger"], ["excitement", "Excitement"], ["silliness", "Silliness"]];
const STRENGTH = ["off", "a bit", "very", "wildly", "overwhelming"];

export function SettingsPanel({ doc, onChanged }: { doc: SettingsDoc; onChanged(): void }) {
  const [draft, setDraft] = useState<Draft>(doc.settings);
  const [note, setNote] = useState("");
  const [base, setBase] = useState(doc);
  const [typed, setTyped] = useState<string | null>(null); // the wait box while it is being edited
  const badWait = typed !== null && !readWait(typed);
  const dirty = badWait || Object.keys(difference(base.settings, draft)).length > 0;
  // Pick up changes made elsewhere unless there are unsaved edits here.
  useEffect(() => { if (!dirty) { setBase(doc); setDraft(doc.settings); } }, [doc.revision]);

  const set = (path: string, value: unknown) => setDraft((current) => {
    const next: any = structuredClone(current);
    const keys = path.split(".");
    keys.slice(0, -1).reduce((o, k) => o[k], next)[keys.at(-1)!] = value;
    return next;
  });

  const apply = async (patch: object) => {
    try {
      const result = await mutate<{ revision: number; settings: Settings }>("PATCH", "/v1/settings", patch, { "If-Match": base.etag });
      setBase({ ...base, settings: result.settings, revision: result.revision, etag: base.etag.replace(/-\d+"$/, `-${result.revision}"`) });
      setDraft(result.settings);
      setTyped(null);
      setNote("Saved. It applies from his next decision.");
      onChanged();
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 412) {
        setBase(doc);
        setDraft(doc.settings);
        setTyped(null);
        setNote("Settings changed somewhere else. They have been reloaded; please make your change again.");
        onChanged();
      } else setNote((problem as Error).message);
    }
  };

  const slider = (path: string, label: string, value: number, words: string[]) => {
    const word = words[Math.round(value * 4)];
    return (
      <label className="row mood" key={path}>{label}
        <input type="range" min={0} max={1} step={0.25} value={value} aria-label={label} aria-valuetext={word}
          onChange={(e) => set(path, Number(e.target.value))} />
        <span aria-hidden="true">{word}</span>
      </label>
    );
  };
  const number = (path: string, label: string, value: number, min: number, max: number, scale = 1) => (
    <label className="row">{label}
      <input type="number" min={min} max={max} value={Math.round(value / scale)}
        onChange={(e) => set(path, Math.min(max, Math.max(min, Number(e.target.value) || min)) * scale)} />
    </label>
  );
  const check = (path: string, label: string, value: boolean, disabled = false) => (
    <label className="row">{label}<input type="checkbox" checked={value} disabled={disabled} onChange={(e) => set(path, e.target.checked)} /></label>
  );

  return (
    <>
      <div className="scroll settings">
        <fieldset>
          <legend>Profile</legend>
          <div className="profiles">
            {PROFILES.map((p) => (
              <button key={p} aria-pressed={base.settings.profile === p} onClick={() => void apply({ profile: p })}>{p}</button>
            ))}
          </div>
          <p className="help">{PROFILE_HELP[base.settings.profile]}</p>
        </fieldset>
        <fieldset>
          <legend>Personality and mood</legend>
          {TRAITS.map(([key, label, words]) => slider(`personality.${key}`, label, (draft.personality as any)[key], words))}
          {check("personality.intense", "Intense feelings (just for fun)", draft.personality.intense)}
          <p className="help">Off, he stays gentle and balanced. On, the sliders below make him act them out strongly.</p>
          {draft.personality.intense && FEELINGS.map(([key, label]) => slider(`personality.feelings.${key}`, label, (draft.personality.feelings as any)[key], STRENGTH))}
        </fieldset>
        <fieldset>
          <legend>Pace and visits</legend>
          <label className="row">Minutes between projects
            <input type="text" value={typed ?? showWait(draft.activity)} aria-invalid={badWait} aria-describedby="wait-help"
              onChange={(e) => {
                setTyped(e.target.value);
                const wait = readWait(e.target.value);
                if (wait) setDraft((current) => ({ ...current, activity: { ...current.activity, ...wait } }));
              }}
              onBlur={() => { if (!badWait) setTyped(null); }} />
          </label>
          <p className={badWait ? "warning" : "help"} id="wait-help">
            {badWait ? "Type minutes from 1 to 1440, such as 15 or 45-85." : "A set time like 15, or a range like 45-85 for a random wait each time."}
          </p>
          {check("activity.inventToys", "He may invent little games himself (uses the making-things helper)", draft.activity.inventToys)}
          {number("activity.workStepSec", "Seconds per creative step", draft.activity.workStepSec, 3, 600)}
          {check("presence.greet", "Wave when you arrive", draft.presence.greet)}
          {number("presence.greetCooldownSec", "Minutes between greetings", draft.presence.greetCooldownSec, 0, 1440, 60)}
        </fieldset>
        <fieldset>
          <legend>Display and privacy</legend>
          <label className="row">Graphics quality
            <select value={draft.display.quality} onChange={(e) => set("display.quality", e.target.value)}>
              <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
            </select>
          </label>
          <label className="row">Reduced motion
            <select value={draft.display.reducedMotion} onChange={(e) => set("display.reducedMotion", e.target.value)}>
              <option value="system">Follow system</option><option value="on">On</option><option value="off">Off</option>
            </select>
          </label>
          {check("display.showDiary", "Show his diary openly", draft.display.showDiary)}
          {check("display.sound", "His sounds: chatter, footsteps, brush and keys", draft.display.sound)}
          {number("display.volume", "Volume (0 to 100)", draft.display.volume, 0, 100)}
          {CHARACTERS.length > 1 && (
            <label className="row">Character
              <select value={draft.display.character} onChange={(e) => set("display.character", e.target.value)}>
                {CHARACTERS.map((id) => <option key={id} value={id}>{id}</option>)}
              </select>
            </label>
          )}
          {number("memory.retentionDays", "Keep memories (days)", draft.memory.retentionDays, 1, 3650)}
          {number("memory.reflectEveryProjects", "Look back every N projects", draft.memory.reflectEveryProjects, 2, 100)}
        </fieldset>
        <fieldset>
          <legend>Thinking: which model does what</legend>
          {doc.making.blocked === "limits_zero" && (
            <p className="warning" role="alert">
              The provider chosen for making things cannot run: its limits below are zero.{" "}
              <button type="button" onClick={() => void apply({ limits: { maxCloudAttempts: 2, maxConcurrentCloud: 1, maxWorkerMsPerWindow: 180000 } })}>
                Allow up to 2 jobs an hour
              </button>
            </p>
          )}
          {doc.making.blocked && doc.making.blocked !== "limits_zero" && doc.making.route !== "local.rules" && (
            <p className="warning">The provider chosen for making things is not being used: {doc.making.blocked.replaceAll("_", " ")}.</p>
          )}
          <p className="hint">Making things sends a project’s title, subject and colours. Chat sends your recent conversation, what he is doing and a few non-private memories. Connect either from a terminal with “claudey providers”.</p>
          <ul className="providers">
            {doc.providers.map((p) => (
              <li key={p.id}><i className={`dot ${p.provider}`} /><strong>{p.label}</strong>
                <small>{p.available ? "ready" : p.reason}</small></li>
            ))}
          </ul>
          {(Object.keys(ROLES) as (keyof typeof ROLES)[]).map((role) => (
            <label className="row" key={role}>{ROLES[role]}
              <select value={draft.routes[role]} onChange={(e) => set(`routes.${role}`, e.target.value)}>
                {doc.providers.map((p) => (
                  <option key={p.id} value={p.id} disabled={!p.available || !p.roles.includes(role)}>
                    {p.label}{p.available ? "" : " (not set up)"}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>Limits for outside services (making things and chat)</legend>
          {check("limits.onlyWhileWatched", "His own projects use outside services only while you are watching", draft.limits.onlyWhileWatched)}
          <p className="help">Used in this window: {doc.usage.attempts} attempts, {Math.round(doc.usage.workerMs / 1000)} s of work.</p>
          {number("limits.windowSec", "Window (minutes)", draft.limits.windowSec, 1, 10080, 60)}
          {number("limits.maxCloudAttempts", "Attempts per window", draft.limits.maxCloudAttempts, 0, 1000)}
          {number("limits.maxConcurrentCloud", "Jobs at once", draft.limits.maxConcurrentCloud, 0, 4)}
          {number("limits.maxWorkerMsPerWindow", "Run time per window (seconds)", draft.limits.maxWorkerMsPerWindow, 0, 86400, 1000)}
          {number("limits.attemptTimeoutMs", "Give up after (seconds)", draft.limits.attemptTimeoutMs, 1, 600, 1000)}
          {check("limits.strict", "Strict: only routes with hard limits (blocks subscriptions, including ChatGPT)", draft.limits.strict)}
          {number("limits.maxChatCalls", "Chat replies per window", draft.limits.maxChatCalls, 0, 1000)}
          {number("limits.maxPaidMicrosPerDay", "Paid spending ceiling per day (US cents)", draft.limits.maxPaidMicrosPerDay, 0, 10000, 10000)}
          {check("allowPaidFallback", "Allow paid API use (Claude Haiku)", draft.allowPaidFallback)}
        </fieldset>
      </div>
      <div className="bar">
        <span role="status">{note}</span>
        <button className="primary" disabled={!dirty || badWait} onClick={() => void apply(difference(base.settings, draft))}>Save changes</button>
      </div>
    </>
  );
}
