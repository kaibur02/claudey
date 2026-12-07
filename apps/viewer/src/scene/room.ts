import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { RoomMap } from "../api";

/** Draws the map the daemon describes (metres, +z toward the viewer). Each prop is built around its own origin;
 *  where it goes comes from services/worldd/worldd/maps. See docs/extending-the-world.md. */

/** What clicking a prop opens. Maps may name new spots; the app ignores ones it has no panel for. */
export type Spot = string;

// Optional model files for {"kind": "model", "file": "name.glb"} props.
const PROP_MODELS = import.meta.glob("../../../../assets/props/*.glb", { eager: true, query: "?url", import: "default" }) as Record<string, string>;

const mat = (color: string, extra: THREE.MeshStandardMaterialParameters = {}) =>
  new THREE.MeshStandardMaterial({ color, roughness: 0.82, ...extra });

function box(w: number, h: number, d: number, color: string, x: number, y: number, z: number): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(color));
  mesh.position.set(x, y, z);
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

function ball(radius: number, color: string, x: number, y: number, z: number, squash = 1): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, 24, 18), mat(color));
  mesh.position.set(x, y, z);
  mesh.scale.y = squash;
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

export class Screen {
  readonly canvas = document.createElement("canvas");
  readonly texture: THREE.CanvasTexture;
  constructor(width: number, height: number, draw: (c: CanvasRenderingContext2D) => void) {
    this.canvas.width = width;
    this.canvas.height = height;
    this.texture = new THREE.CanvasTexture(this.canvas);
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.anisotropy = 4;
    this.paint(draw);
  }
  paint(draw: (c: CanvasRenderingContext2D) => void) {
    draw(this.canvas.getContext("2d")!);
    this.texture.needsUpdate = true;
  }
}

const blank = (color: string) => (c: CanvasRenderingContext2D) => { c.fillStyle = color; c.fillRect(0, 0, 800, 600); };

function floorTexture(): THREE.Texture {
  const screen = new Screen(1024, 768, (c) => {
    const tones = ["#E3B98F", "#DDB087", "#E8C199", "#DAAD83"];
    for (let row = 0; row < 12; row++) {
      let x = -((row * 197) % 300);
      for (let i = 0; x < 1024; i++) {
        const length = 230 + ((row * 53 + i * 101) % 140);
        c.fillStyle = tones[(row * 3 + i) % tones.length];
        c.fillRect(x, row * 64, length, 64);
        c.fillStyle = "rgba(120,70,40,0.18)";
        c.fillRect(x, row * 64, 2, 64);
        x += length;
      }
      c.fillStyle = "rgba(120,70,40,0.2)";
      c.fillRect(0, row * 64, 1024, 2);
    }
  });
  return screen.texture;
}

function drawSky(c: CanvasRenderingContext2D, hour: number) {
  const night = hour < 6 || hour >= 20;
  const edge = (hour >= 6 && hour < 9) || (hour >= 17 && hour < 20);
  const [top, bottom] = night ? ["#1F2747", "#4A4E7C"] : edge ? ["#8C9BD6", "#FFC59C"] : ["#9ACBEA", "#E6F4F6"];
  const gradient = c.createLinearGradient(0, 0, 0, 384);
  gradient.addColorStop(0, top);
  gradient.addColorStop(1, bottom);
  c.fillStyle = gradient;
  c.fillRect(0, 0, 512, 384);
  c.fillStyle = night ? "#F6F0CF" : "#FFE39A";
  c.beginPath();
  c.arc(390, edge ? 250 : 90, 36, 0, Math.PI * 2);
  c.fill();
  if (night) {
    c.fillStyle = "#FFFFFF";
    for (let i = 0; i < 40; i++) c.fillRect((i * 131) % 500, (i * 71) % 250, 3, 3);
  } else {
    c.fillStyle = "rgba(255,255,255,0.85)";
    for (const [x, y] of [[110, 90], [250, 160]]) {
      for (const [dx, r] of [[-30, 22], [0, 32], [32, 22]]) { c.beginPath(); c.arc(x + dx, y, r, 0, 7); c.fill(); }
    }
  }
  c.fillStyle = night ? "#22304A" : "#8FC1A0";
  c.beginPath();
  c.moveTo(0, 384);
  for (let x = 0; x <= 512; x += 32) c.lineTo(x, 320 + Math.sin(x / 70) * 22);
  c.lineTo(512, 384);
  c.fill();
}

export interface Room {
  group: THREE.Group;
  easel: Screen;
  wall: Screen;
  monitor: Screen;
  hits: THREE.Object3D[];
  /** Floor extents over every area: [minX, minZ, maxX, maxZ]. */
  extent: [number, number, number, number];
  setHour(hour: number): void;
}

interface Screens { easel: Screen; wall: Screen; monitor: Screen; sky: Screen }
type Prop = RoomMap["props"][number];
type Builder = (prop: Prop, screens: Screens) => THREE.Object3D[];

const picture = (screen: Screen, w: number, h: number) =>
  new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: screen.texture }));

const PROPS: Record<string, Builder> = {
  rug: () => ([[1.35, "#F3A98B", 0.004], [1.05, "#FBD9C2", 0.006], [0.7, "#A9D8C6", 0.008]] as const).map(([r, color, y]) => {
    const rug = new THREE.Mesh(new THREE.CircleGeometry(r, 48), mat(color));
    rug.rotation.x = -Math.PI / 2;
    rug.position.y = y;
    rug.receiveShadow = true;
    return rug;
  }),

  // Hangs on a wall facing +z.
  window: (_, { sky }) => {
    const pane = picture(sky, 1.5, 1.1);
    pane.position.set(0, 1.35, 0.015);
    return [pane, box(1.66, 0.09, 0.08, "#FFF8EF", 0, 1.94, 0.03), box(1.74, 0.1, 0.2, "#FFF8EF", 0, 0.77, 0.09),
      box(0.09, 1.2, 0.08, "#FFF8EF", -0.8, 1.35, 0.03), box(0.09, 1.2, 0.08, "#FFF8EF", 0.8, 1.35, 0.03),
      box(0.05, 1.1, 0.04, "#FFF8EF", 0, 1.35, 0.035), box(1.5, 0.05, 0.04, "#FFF8EF", 0, 1.35, 0.035)];
  },

  // His latest finished painting, framed.
  picture: (_, { wall }) => {
    const framed = picture(wall, 1.04, 0.78);
    framed.position.set(0, 1.45, 0.055);
    return [box(1.18, 0.92, 0.06, "#B9754F", 0, 1.45, 0.02), framed];
  },

  // Low desk and computer; the screen faces +x.
  desk: (_, { monitor }) => {
    const screen = picture(monitor, 0.64, 0.44);
    screen.rotation.y = Math.PI / 2;
    screen.position.set(-0.116, 0.66, 0);
    const parts: THREE.Object3D[] = [box(0.7, 0.06, 1.3, "#C98A5E", 0, 0.31, 0),
      box(0.06, 0.7 * 0.74, 0.7, "#FFF3E6", -0.16, 0.66, 0), box(0.1, 0.12, 0.12, "#FFF3E6", -0.17, 0.38, 0),
      box(0.2, 0.025, 0.5, "#FBE3D1", 0.21, 0.352, 0), screen];
    for (const dx of [-0.3, 0.3]) for (const dz of [-0.6, 0.6]) parts.push(box(0.06, 0.28, 0.06, "#A96F49", dx, 0.14, dz));
    return parts;
  },

  easel: (_, { easel }) => {
    const canvas = picture(easel, 0.92, 0.69);
    canvas.position.set(0, 0.75, 0.047);
    const parts: THREE.Object3D[] = [canvas, box(0.98, 0.75, 0.05, "#FFF6E8", 0, 0.75, 0.015), box(1.06, 0.06, 0.14, "#B9754F", 0, 0.35, 0.06)];
    for (const [x, tilt] of [[-0.42, 0.09], [0.42, -0.09]]) {
      const leg = box(0.055, 1.3, 0.055, "#B9754F", x, 0.62, -0.02);
      leg.rotation.z = tilt;
      parts.push(leg);
    }
    const back = box(0.055, 1.25, 0.055, "#A96F49", 0, 0.58, -0.28);
    back.rotation.x = 0.4;
    return [...parts, back];
  },

  cushion: () => [ball(0.62, "#9FB3F7", 0, 0.03, 0, 0.18), ball(0.4, "#B8C7FA", 0, 0.07, 0, 0.16)],

  // Stands against a wall on its +x side.
  bookshelf: () => {
    const parts: THREE.Object3D[] = [box(0.36, 1.35, 1.1, "#C98A5E", 0, 0.675, 0)];
    const spines = ["#FF9E77", "#84D9BD", "#9FB3F7", "#FFD27D", "#E48BA0", "#FFF1E0"];
    for (let row = 0; row < 3; row++) {
      let z = -0.48;
      for (let i = 0; z < 0.45; i++) {
        const w = 0.06 + ((row + i * 3) % 4) * 0.018;
        const h = 0.24 + ((row * 2 + i) % 3) * 0.04;
        parts.push(box(0.06, h, w, spines[(row * 5 + i) % spines.length], -0.2, 0.12 + row * 0.43 + h / 2, z + w / 2));
        z += w + 0.012;
      }
      parts.push(box(0.4, 0.035, 1.12, "#A96F49", -0.02, 0.1 + row * 0.43, 0));
    }
    return parts;
  },

  plant: (prop) => {
    const s = prop.size ?? 1;
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.2 * s, 0.15 * s, 0.32 * s, 24), mat("#E07F5C"));
    pot.position.y = 0.16 * s;
    pot.castShadow = true;
    return [pot, ...[[0, 0.52, 0, 0.23], [-0.14, 0.42, 0.05, 0.16], [0.14, 0.44, -0.04, 0.17], [0.02, 0.7, 0.02, 0.14]]
      .map(([dx, dy, dz, r]) => ball(r * s, "#6FBF97", dx * s, dy * s, dz * s))];
  },

  model: (prop) => {
    const url = Object.entries(PROP_MODELS).find(([path]) => path.endsWith(`/${prop.file}`))?.[1];
    const holder = new THREE.Group();
    holder.scale.setScalar(prop.size ?? 1);
    if (url) void new GLTFLoader().loadAsync(url).then((gltf) => holder.add(gltf.scene));
    else console.warn(`no prop model named ${prop.file}`);
    return [holder];
  },
};

// A thing he invented: plain shapes only. Values are held in bounds again here, whatever was stored.
PROPS.custom = (prop) => {
  const clamp = (v: number, low: number, high: number) => (Number.isFinite(v) ? Math.min(high, Math.max(low, v)) : low);
  const shapes: Record<string, () => THREE.BufferGeometry> = {
    box: () => new THREE.BoxGeometry(1, 1, 1),
    cylinder: () => new THREE.CylinderGeometry(0.5, 0.5, 1, 24),
    cone: () => new THREE.ConeGeometry(0.5, 1, 24),
    sphere: () => new THREE.SphereGeometry(0.5, 20, 16),
  };
  return (prop.item?.parts ?? []).slice(0, 24).flatMap((part) => {
    const make = shapes[part.shape];
    if (!make) return [];
    const color = /^#[0-9a-fA-F]{6}$/.test(part.color) ? part.color : "#cccccc";
    const mesh = new THREE.Mesh(make(), mat(color, part.glow ? { emissive: new THREE.Color(color), emissiveIntensity: 0.7 } : {}));
    mesh.scale.set(clamp(part.size[0], 0.02, 1.5), clamp(part.size[1], 0.02, 1.5), clamp(part.size[2], 0.02, 1.5));
    mesh.position.set(clamp(part.at[0], -0.8, 0.8), clamp(part.at[1], 0, 2.4), clamp(part.at[2], -0.8, 0.8));
    mesh.rotation.y = part.turn ?? 0;
    mesh.castShadow = mesh.receiveShadow = true;
    return [mesh];
  });
};

// The colour of each kind that a new look may change.
const MAIN_COLOR: Record<string, string> = {
  rug: "#F3A98B", desk: "#C98A5E", easel: "#B9754F", cushion: "#9FB3F7", bookshelf: "#C98A5E", plant: "#E07F5C",
  window: "#FFF8EF", picture: "#B9754F",
};

function recolor(parts: THREE.Object3D[], from: string, to: string) {
  const old = new THREE.Color(from);
  for (const part of parts) {
    part.traverse((node) => {
      const material = (node as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
      if (material?.color && !material.map && material.color.equals(old)) material.color.set(to);
    });
  }
}

function buildArea(area: RoomMap["areas"][number]): THREE.Object3D[] {
  const [x0, z0, x1, z1] = area.rect;
  const w = x1 - x0, d = z1 - z0, cx = (x0 + x1) / 2, cz = (z0 + z1) / 2;
  let surface = mat("#9CCB8A");
  if (area.ground === "planks") {
    const planks = floorTexture();
    planks.wrapS = planks.wrapT = THREE.RepeatWrapping;
    planks.repeat.set(w / 8, d / 6);
    surface = mat(area.floorColor ?? "#ffffff", { map: planks });
  } else if (area.floorColor) surface = mat(area.floorColor);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), surface);
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(cx, 0, cz);
  floor.receiveShadow = true;
  const parts: THREE.Object3D[] = [floor, box(w + 0.2, 0.12, d + 0.2, area.ground === "planks" ? "#B98760" : "#7FAE70", cx, -0.065, cz)];
  const walls = area.walls ?? [];
  if (walls.includes("back")) parts.push(box(w + 0.2, 2.6, 0.12, area.wallColor ?? "#F6E3D0", cx, 1.3, z0 - 0.06), box(w, 0.14, 0.03, "#E5B996", cx, 0.07, z0 + 0.015));
  if (walls.includes("left")) parts.push(box(0.12, 2.6, d + 0.2, area.wallColor ?? "#EFD6C1", x0 - 0.06, 1.3, cz), box(0.03, 0.14, d, "#E5B996", x0 + 0.015, 0.07, cz));
  if (walls.includes("right")) parts.push(box(0.12, 2.6, d + 0.2, area.wallColor ?? "#EFD6C1", x1 + 0.06, 1.3, cz), box(0.03, 0.14, d, "#E5B996", x1 - 0.015, 0.07, cz));
  return parts;
}

export function buildRoom(map: RoomMap): Room {
  const group = new THREE.Group();
  const hits: THREE.Object3D[] = [];
  const screens: Screens = {
    easel: new Screen(800, 600, blank("#FFFDF8")),
    wall: new Screen(800, 600, blank("#F3E7DA")),
    monitor: new Screen(640, 440, blank("#33293A")),
    sky: new Screen(512, 384, (c) => drawSky(c, new Date().getHours())),
  };
  for (const area of map.areas) group.add(...buildArea(area));
  for (const prop of map.props) {
    const build = PROPS[prop.kind];
    if (!build) { console.warn(`the viewer has no prop called ${prop.kind}`); continue; }
    const holder = new THREE.Group();
    const parts = build(prop, screens);
    if (prop.color && MAIN_COLOR[prop.kind]) recolor(parts, MAIN_COLOR[prop.kind], prop.color);
    holder.add(...parts);
    if (prop.kind === "rug" || prop.kind === "cushion") holder.scale.setScalar(prop.size ?? 1);
    holder.position.set(prop.at[0], 0, prop.at[1]);
    holder.rotation.y = prop.turn ?? 0;
    group.add(holder);
    if (prop.spot) {
      holder.userData.spot = prop.spot;
      hits.push(holder);
    }
  }
  const rects = map.areas.map((a) => a.rect);
  const extent: Room["extent"] = [Math.min(...rects.map((r) => r[0])), Math.min(...rects.map((r) => r[1])),
    Math.max(...rects.map((r) => r[2])), Math.max(...rects.map((r) => r[3]))];
  return { group, easel: screens.easel, wall: screens.wall, monitor: screens.monitor, hits, extent,
    setHour: (hour) => screens.sky.paint((c) => drawSky(c, hour)) };
}
