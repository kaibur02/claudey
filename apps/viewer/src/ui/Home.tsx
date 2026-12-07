// Every arrangement of his room, with a picture. Only you can change which one he lives in.
import { useEffect, useRef, useState } from "react";
import { get, mutate, type Arrangement } from "../api";
import { preview } from "../scene/preview";
import { Looks } from "./Looks";

const FILTERS = [["saved", "Saved"], ["proposed", "Ideas waiting"], ["archived", "Archived"], ["all", "All"]] as const;
type Filter = (typeof FILTERS)[number][0];

const matches = (a: Arrangement, filter: Filter) =>
  filter === "all" || a.current && filter === "saved" || a.status === filter || filter === "saved" && a.status === "proposed";

function Picture({ arrangement, large }: { arrangement: Arrangement; large?: boolean }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const id = requestAnimationFrame(() => setUrl(preview(arrangement.id, arrangement.room, large ? 1200 : 480, large ? 825 : 330)));
    return () => cancelAnimationFrame(id);
  }, [arrangement.id, large]);
  return url ? <img src={url} alt="" /> : <span className="locked">{large ? "No 3D preview here" : "…"}</span>;
}

function Larger({ arrangement, onApply, onClose }: { arrangement: Arrangement; onApply(): void; onClose(): void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return (
    <dialog ref={dialog} className="viewer" onClose={onClose} aria-label={arrangement.title}>
      <header>
        <h2>{arrangement.title}</h2>
        <button onClick={onClose} aria-label="Close">✕</button>
      </header>
      <Picture arrangement={arrangement} large />
      <footer>
        <small>{arrangement.changes.join(", ") || "As he first moved in"}</small>
        {arrangement.current ? <b>He is living in this one</b>
          : <button className="primary" disabled={arrangement.broken} onClick={onApply}>Use this room</button>}
      </footer>
    </dialog>
  );
}

export function Home({ version, name, character, onLook }: { version: number; name: string; character: string; onLook(id: string): void }) {
  const [items, setItems] = useState<Arrangement[]>([]);
  const [filter, setFilter] = useState<Filter>("saved");
  const [open, setOpen] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [error, setError] = useState("");
  const asked = useRef(0);
  // Only the newest answer counts: a slower, older one must not put the old list back.
  const load = () => {
    const mine = ++asked.current;
    return get<{ arrangements: Arrangement[] }>("/v1/home").then((d) => { if (mine === asked.current) setItems(d.arrangements); });
  };
  useEffect(() => { void load(); }, [version]);

  const act = (method: "POST" | "DELETE", path: string, body?: unknown) => {
    setError("");
    setDeleting(null);
    return mutate(method, path, body).then(load, (problem: Error) => setError(problem.message));
  };
  const apply = (id: string) => { setOpen(null); void act("POST", `/v1/home/${id}/apply`); };

  const shown = items.filter((a) => matches(a, filter));
  const opened = items.find((a) => a.id === open);
  return (
    <>
      <Looks current={character} onPick={onLook} />
      <div className="bar">
        <label>Show{" "}
          <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
            {FILTERS.map(([id, label]) => <option key={id} value={id}>{label} ({items.filter((a) => matches(a, id)).length})</option>)}
          </select>
        </label>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll rooms">
        {!shown.length && <p className="empty">Nothing here.</p>}
        {filter === "saved" && items.length === 1 && (
          <p className="empty">Ask {name} to change his room, for example “put a cat bed by the window”. His ideas appear here for you to approve.</p>
        )}
        {shown.map((a) => (
          <figure key={a.id} className={a.current ? "current" : ""}>
            <button className="thumb" onClick={() => setOpen(a.id)} aria-label={`Look at ${a.title}`}><Picture arrangement={a} /></button>
            <figcaption>
              <strong>{a.title}</strong>
              {a.current && <b className="tag">In use</b>}
              {a.status === "proposed" && <b className="tag idea">Waiting for your OK</b>}
              {a.status === "archived" && <b className="tag">Archived</b>}
              {a.broken && <b className="tag">No longer fits</b>}
              {a.changes.length > 0 && <small>{a.changes.join(", ")}</small>}
              <span className="actions">
                {!a.current && <button className="primary" disabled={a.broken} onClick={() => apply(a.id)}>Use this</button>}
                {!a.current && a.id !== "original" && (
                  <button onClick={() => void act("POST", `/v1/home/${a.id}/archive`, { archived: a.status !== "archived" })}>
                    {a.status === "archived" ? "Bring back" : "Archive"}
                  </button>
                )}
                {!a.current && a.id !== "original" && (deleting === a.id
                  ? <><button className="danger" onClick={() => void act("DELETE", `/v1/home/${a.id}`)}>Delete for good</button>
                      <button onClick={() => setDeleting(null)}>Keep</button></>
                  : <button onClick={() => setDeleting(a.id)}>Delete</button>)}
              </span>
            </figcaption>
          </figure>
        ))}
      </div>
      {opened && <Larger key={opened.id} arrangement={opened} onApply={() => apply(opened.id)} onClose={() => setOpen(null)} />}
    </>
  );
}
