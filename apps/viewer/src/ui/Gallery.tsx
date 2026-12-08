import { useEffect, useRef, useState } from "react";
import { getText, type GalleryItem } from "../api";

const preview = (a: GalleryItem, revision = a.revision) => `/v1/artifacts/${a.id}/preview?revision=${revision}`;

function NoteText({ artifact, short, revision = artifact.revision }: { artifact: GalleryItem; short?: boolean; revision?: number }) {
  const [text, setText] = useState("");
  useEffect(() => { void getText(preview(artifact, revision)).then(setText); }, [artifact.id, revision]);
  return <pre className={short ? "thumb-text" : "note-text"}>{short ? text.replace(/^# /, "").slice(0, 160) : text}</pre>;
}

export function Viewer({ artifact, showDiary, onClose }: { artifact: GalleryItem; showDiary: boolean; onClose(): void }) {
  const [peek, setPeek] = useState(false);
  const [chosen, setChosen] = useState<number | null>(null);
  const revision = chosen ?? artifact.revision;
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const hidden = artifact.visibility === "private" && !showDiary && !peek;
  const base = `/v1/artifacts/${artifact.id}/download`;
  return (
    <dialog ref={dialog} className="viewer" onClose={onClose} aria-label={artifact.title}>
      <header>
        <h2>{artifact.title}</h2>
        <button onClick={onClose} aria-label="Close">✕</button>
      </header>
      {hidden ? (
        <div className="private">
          <p>This is his diary. It is your world, so you can read it if you like.</p>
          <button onClick={() => setPeek(true)}>Peek anyway</button>
        </div>
      ) : artifact.kind === "app" ? (
        // allow-scripts without allow-same-origin: it can run, but cannot touch this page or your sign-in.
        <iframe className="app-frame" sandbox="allow-scripts allow-pointer-lock" src={`/v1/artifacts/${artifact.id}/run`} title={artifact.title} />
      ) : artifact.kind === "drawing" ? <img src={preview(artifact, revision)} alt={artifact.title} />
        : <NoteText artifact={artifact} revision={revision} />}
      {!hidden && artifact.revision > 1 && (
        <label className="history">
          How it was made
          <input type="range" min={1} max={artifact.revision} value={revision} aria-valuetext={`step ${revision} of ${artifact.revision}`}
            onChange={(e) => setChosen(Number(e.target.value))} />
          <span>{revision} / {artifact.revision}</span>
        </label>
      )}
      <footer>
        <small>
          {artifact.inProgress ? "Still working on it · " : ""}revision {revision} · made by {artifact.provenance} ·
          newest file sha256 <code title={artifact.digest}>{artifact.digest.slice(0, 12)}</code>
        </small>
        <span>
          {artifact.kind === "drawing" && <a className="button primary" href={`${base}?format=png&revision=${revision}`} download>Save PNG</a>}
          <a className="button" href={`${base}?revision=${revision}`} download>{{ drawing: "Save editable JSON", note: "Save Markdown", app: "Save web page" }[artifact.kind]}</a>
        </span>
      </footer>
    </dialog>
  );
}

export function Gallery({ artifacts, showDiary, onOpen }: { artifacts: GalleryItem[]; showDiary: boolean; onOpen(id: string): void }) {
  const [selected, setSelected] = useState<string[]>([]);
  if (!artifacts.length) return <div className="scroll"><p className="empty">Nothing made yet. Give him a minute or two.</p></div>;
  const showsWords = (a: GalleryItem) => a.kind === "note" && (a.visibility !== "private" || showDiary);
  const toggle = (id: string) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  return (
    <>
      <div className="scroll gallery">
        {artifacts.map((artifact) => (
          <figure key={artifact.id}>
            {/* A written page is named by its own words, so what is read out matches what is shown. */}
            <button className="thumb" onClick={() => onOpen(artifact.id)} aria-label={showsWords(artifact) ? undefined : `Open ${artifact.title}`}>
              {showsWords(artifact) && <span className="sr-only">Open {artifact.title}: </span>}
              {artifact.kind === "app" ? <span className="locked">▶ open</span>
                : artifact.kind === "drawing" ? <img src={preview(artifact)} alt="" loading="lazy" />
                : artifact.visibility === "private" && !showDiary ? <span className="locked">diary</span>
                : <NoteText artifact={artifact} short />}
            </button>
            <figcaption>
              <label>
                <input type="checkbox" checked={selected.includes(artifact.id)} onChange={() => toggle(artifact.id)} />
                {artifact.title}{artifact.inProgress ? " (in progress)" : ""}
              </label>
            </figcaption>
          </figure>
        ))}
      </div>
      <div className="bar">
        <span>{selected.length} selected</span>
        <a className={`button ${selected.length ? "primary" : "disabled"}`} aria-disabled={!selected.length}
          href={selected.length ? `/v1/export?ids=${selected.join(",")}` : undefined} download>Export zip</a>
      </div>
    </>
  );
}
