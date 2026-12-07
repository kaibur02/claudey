// Which body he wears. One tap; his name, memories and artwork stay the same.
const MANIFESTS = import.meta.glob("../../../../assets/characters/*/manifest.json", { eager: true, import: "default" }) as Record<string, { label?: string }>;
const PICTURES = import.meta.glob("../../../../assets/characters/*/previews/front.png", { eager: true, query: "?url", import: "default" }) as Record<string, string>;

const LOOKS = Object.entries(MANIFESTS).map(([path, manifest]) => {
  const id = path.split("/").at(-2)!;
  return { id, label: manifest.label ?? id, picture: PICTURES[path.replace("manifest.json", "previews/front.png")] };
}).sort((a, b) => a.id.localeCompare(b.id));

export function Looks({ current, onPick }: { current: string; onPick(id: string): void }) {
  if (LOOKS.length < 2) return null;
  return (
    <div className="looks" role="group" aria-label="His look">
      {LOOKS.map((look) => (
        <button key={look.id} aria-pressed={look.id === current} onClick={() => look.id !== current && onPick(look.id)}>
          {look.picture && <img src={look.picture} alt="" />}
          <span>{look.label}</span>
        </button>
      ))}
    </div>
  );
}
