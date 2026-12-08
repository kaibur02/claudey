import { useEffect, useState } from "react";
import type { Settings } from "../api";
import type { Playlist } from "../sound";

function Volume({ label, value, onSet }: { label: string; value: number; onSet(v: number): void }) {
  const [dragged, setDragged] = useState<number | null>(null);
  const done = () => { if (dragged !== null && dragged !== value) onSet(dragged); };
  useEffect(() => setDragged(null), [value]);
  return (
    <input type="range" min={0} max={100} step={5} aria-label={label} value={dragged ?? value}
      onChange={(e) => setDragged(Number(e.target.value))} onPointerUp={done} onKeyUp={done} onBlur={done} />
  );
}

export function SoundMenu({ display, playlist, trackId, onChange, onOpen }: {
  display: Settings["display"]; playlist: Playlist | null; trackId: string;
  onChange(patch: Partial<Settings["display"]>): void; onOpen(): void;
}) {
  const [open, setOpen] = useState(false);
  const tracks = playlist?.tracks ?? [];
  const index = tracks.findIndex((t) => t.id === trackId);
  const muted = !display.sound && !display.music;
  return (
    <div className="sound" onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <button aria-label="Sound" aria-expanded={open} onClick={() => { if (!open) onOpen(); setOpen(!open); }}>
        {muted ? "🔇" : "🔊"}
      </button>
      {open && (
        <div className="card sound-menu" role="group" aria-label="Sound">
          <label><input type="checkbox" checked={display.music} onChange={(e) => onChange({ music: e.target.checked })} /> Music</label>
          <Volume label="Music volume" value={display.musicVolume} onSet={(musicVolume) => onChange({ musicVolume })} />
          <div className="track">
            <span>{tracks[index]?.name ?? "No tracks found"}</span>
            <button disabled={tracks.length < 2} onClick={() => onChange({ musicTrack: tracks[(index + 1) % tracks.length].id, music: true })}>
              Switch track
            </button>
          </div>
          <label><input type="checkbox" checked={display.sound} onChange={(e) => onChange({ sound: e.target.checked })} /> His sounds</label>
          <Volume label="His sounds volume" value={display.volume} onSet={(volume) => onChange({ volume })} />
          {playlist?.problems.map((problem) => <p key={problem} className="warn">{problem}</p>)}
        </div>
      )}
    </div>
  );
}
