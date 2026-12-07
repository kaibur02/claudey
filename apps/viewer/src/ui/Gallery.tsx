import { useEffect, useRef, useState } from "react";
import { getText, type GalleryItem } from "../api";

const preview = (a: GalleryItem) => `/v1/artifacts/${a.id}/preview?revision=${a.revision}`;

function NoteText({ artifact, short }: { artifact: GalleryItem; short?: boolean }) {
  const [text, setText] = useState("");
  useEffect(() => { void getText(preview(artifact)).then(setText); }, [artifact.id, artifact.revision]);
  return <pre className={short ? "thumb-text" : "note-text"}>{short ? text.replace(/^# /, "").slice(0, 160) : text}</pre>;
}

export function Viewer({ artifact, showDiary, onClose }: { artifact: GalleryItem; showDiary: boolean; onClose(): void }) {
  const [peek, setPeek] = useState(false);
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
      ) : artifact.kind === "drawing" ? <img src={preview(artifact)} alt={artifact.title} /> : <NoteText artifact={artifact} />}
      <footer>
        <small>
          {artifact.inProgress ? "Still working on it · " : ""}revision {artifact.revision} · made by {artifact.provenance} ·
          sha256 <code title={artifact.digest}>{artifact.digest.slice(0, 12)}</code>
        </small>
        <span>
          {artifact.kind === "drawing" && <a className="button primary" href={`${base}?format=png`} download>Save PNG</a>}
          <a className="button" href={base} download>{artifact.kind === "drawing" ? "Save editable JSON" : "Save Markdown"}</a>
        </span>
      </footer>
    </dialog>
  );
}

export function Gallery({ artifacts, showDiary, onOpen }: { artifacts: GalleryItem[]; showDiary: boolean; onOpen(id: string): void }) {
  const [selected, setSelected] = useState<string[]>([]);
  if (!artifacts.length) return <div className="scroll"><p className="empty">Nothing made yet. Give him a minute or two.</p></div>;
  const toggle = (id: string) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  return (
    <>
      <div className="scroll gallery">
        {artifacts.map((artifact) => (
          <figure key={artifact.id}>
            <button className="thumb" onClick={() => onOpen(artifact.id)} aria-label={`Open ${artifact.title}`}>
              {artifact.kind === "drawing" ? <img src={preview(artifact)} alt="" loading="lazy" />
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
