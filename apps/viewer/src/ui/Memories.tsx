import { useEffect, useState } from "react";
import { get, mutate, type MemoryItem } from "../api";

const KIND: Record<string, string> = { episode: "Did", heard: "Heard", reflection: "Looking back" };

export function Memories({ version }: { version: number }) {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [preferences, setPreferences] = useState<Record<string, number>>({});
  const [query, setQuery] = useState("");
  const [confirming, setConfirming] = useState("");
  const load = () => get<{ memories: MemoryItem[]; preferences: Record<string, number> }>(
    `/v1/memories?limit=100${query ? `&q=${encodeURIComponent(query)}` : ""}`,
  ).then((r) => { setItems(r.memories); setPreferences(r.preferences); });
  useEffect(() => { void load(); }, [query, version]);

  const taste = Object.entries(preferences).filter(([, v]) => Math.abs(v) >= 0.1).sort((a, b) => b[1] - a[1]);
  return (
    <>
      <div className="bar"><input type="search" aria-label="Search memories" placeholder="Search memories…" value={query} onChange={(e) => setQuery(e.target.value)} /></div>
      <div className="scroll">
        {taste.length > 0 && (
          <p className="taste">
            {taste.map(([key, value]) => (
              <span key={key} className={value > 0 ? "likes" : "dislikes"}>{value > 0 ? "♥" : "✕"} {key.replace(/^\w+:/, "")}</span>
            ))}
          </p>
        )}
        {!items.length && <p className="empty">No memories {query ? "match" : "yet"}.</p>}
        <ul className="list">
          {items.map((item) => (
            <li key={item.id}>
              <div>
                <strong>{KIND[item.kind] ?? item.kind}</strong> {item.text}
                <small>{new Date(item.at).toLocaleString()}</small>
              </div>
              {confirming === item.id
                ? <button className="danger" onClick={() => void mutate("DELETE", `/v1/memories/${item.id}`).then(load)}>Really forget</button>
                : <button onClick={() => setConfirming(item.id)}>Forget</button>}
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
