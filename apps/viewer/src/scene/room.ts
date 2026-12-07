import * as THREE from "three";

/** Builds the room. Station positions mirror services/worldd/worldd/room.py (metres, +z toward the viewer). */

export type Spot = "easel" | "desk" | "wall" | "window" | "cushion" | "shelf" | "creature";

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
  setHour(hour: number): void;
}

export function buildRoom(): Room {
  const group = new THREE.Group();
  const hits: THREE.Object3D[] = [];
  const station = (spot: Spot, ...parts: THREE.Object3D[]) => {
    const holder = new THREE.Group();
    holder.add(...parts);
    holder.userData.spot = spot;
    group.add(holder);
    hits.push(holder);
    return holder;
  };

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(8, 6), mat("#ffffff", { map: floorTexture() }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  group.add(floor);
  group.add(box(8.2, 0.12, 6.2, "#B98760", 0, -0.065, 0));
  group.add(box(8.2, 2.6, 0.12, "#F6E3D0", 0, 1.3, -3.06));
  group.add(box(0.12, 2.6, 6.2, "#EFD6C1", -4.06, 1.3, 0));
  group.add(box(8.0, 0.14, 0.03, "#E5B996", 0, 0.07, -2.985));
  group.add(box(0.03, 0.14, 6.0, "#E5B996", -3.985, 0.07, 0));

  // rug
  for (const [r, color, y] of [[1.35, "#F3A98B", 0.004], [1.05, "#FBD9C2", 0.006], [0.7, "#A9D8C6", 0.008]] as const) {
    const rug = new THREE.Mesh(new THREE.CircleGeometry(r, 48), mat(color));
    rug.rotation.x = -Math.PI / 2;
    rug.position.set(0, y, 0.7);
    rug.receiveShadow = true;
    group.add(rug);
  }

  // window
  const sky = new Screen(512, 384, (c) => drawSky(c, new Date().getHours()));
  const pane = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 1.1), new THREE.MeshBasicMaterial({ map: sky.texture }));
  pane.position.set(0, 1.35, -2.985);
  station("window", pane, box(1.66, 0.09, 0.08, "#FFF8EF", 0, 1.94, -2.97), box(1.74, 0.1, 0.2, "#FFF8EF", 0, 0.77, -2.91),
    box(0.09, 1.2, 0.08, "#FFF8EF", -0.8, 1.35, -2.97), box(0.09, 1.2, 0.08, "#FFF8EF", 0.8, 1.35, -2.97),
    box(0.05, 1.1, 0.04, "#FFF8EF", 0, 1.35, -2.965), box(1.5, 0.05, 0.04, "#FFF8EF", 0, 1.35, -2.965));

  // framed picture: his latest finished painting
  const wall = new Screen(800, 600, blank("#F3E7DA"));
  const framed = new THREE.Mesh(new THREE.PlaneGeometry(1.04, 0.78), new THREE.MeshBasicMaterial({ map: wall.texture }));
  framed.position.set(-2.2, 1.45, -2.945);
  station("wall", box(1.18, 0.92, 0.06, "#B9754F", -2.2, 1.45, -2.98), framed);

  // low desk and its computer, against the left wall
  const monitor = new Screen(640, 440, blank("#33293A"));
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.64, 0.44), new THREE.MeshBasicMaterial({ map: monitor.texture }));
  screen.rotation.y = Math.PI / 2;
  screen.position.set(-3.466, 0.66, -0.5);
  const deskParts = [box(0.7, 0.06, 1.3, "#C98A5E", -3.35, 0.31, -0.5),
    box(0.06, 0.7 * 0.74, 0.5, "#FFF3E6", -3.51, 0.66, -0.5), box(0.1, 0.12, 0.12, "#FFF3E6", -3.52, 0.38, -0.5),
    box(0.2, 0.025, 0.5, "#FBE3D1", -3.14, 0.352, -0.5), screen];
  deskParts[1].scale.z = 1.4;
  for (const dx of [-0.3, 0.3]) for (const dz of [-0.6, 0.6]) deskParts.push(box(0.06, 0.28, 0.06, "#A96F49", -3.35 + dx, 0.14, -0.5 + dz));
  station("desk", ...deskParts);

  // easel, turned toward where he stands
  const easelGroup = new THREE.Group();
  easelGroup.position.set(2.6, 0, -1.35);
  easelGroup.rotation.y = -0.78; // both he and the viewer can see the canvas
  const easel = new Screen(800, 600, blank("#FFFDF8"));
  const canvas = new THREE.Mesh(new THREE.PlaneGeometry(0.92, 0.69), new THREE.MeshBasicMaterial({ map: easel.texture }));
  canvas.position.set(0, 0.75, 0.047);
  easelGroup.add(canvas, box(0.98, 0.75, 0.05, "#FFF6E8", 0, 0.75, 0.015), box(1.06, 0.06, 0.14, "#B9754F", 0, 0.35, 0.06));
  for (const [x, tilt] of [[-0.42, 0.09], [0.42, -0.09]]) {
    const leg = box(0.055, 1.3, 0.055, "#B9754F", x, 0.62, -0.02);
    leg.rotation.z = tilt;
    easelGroup.add(leg);
  }
  const back = box(0.055, 1.25, 0.055, "#A96F49", 0, 0.58, -0.28);
  back.rotation.x = 0.4;
  easelGroup.add(back);
  station("easel", easelGroup);

  // cushion
  station("cushion", ball(0.62, "#9FB3F7", -2.2, 0.03, 1.5, 0.18), ball(0.4, "#B8C7FA", -2.2, 0.07, 1.5, 0.16));

  // bookshelf
  const shelf: THREE.Object3D[] = [box(0.36, 1.35, 1.1, "#C98A5E", 3.72, 0.675, 0.7)];
  const spines = ["#FF9E77", "#84D9BD", "#9FB3F7", "#FFD27D", "#E48BA0", "#FFF1E0"];
  for (let row = 0; row < 3; row++) {
    let z = 0.22;
    for (let i = 0; z < 1.15; i++) {
      const w = 0.06 + ((row + i * 3) % 4) * 0.018;
      const h = 0.24 + ((row * 2 + i) % 3) * 0.04;
      shelf.push(box(0.06, h, w, spines[(row * 5 + i) % spines.length], 3.52, 0.12 + row * 0.43 + h / 2, z + w / 2));
      z += w + 0.012;
    }
    shelf.push(box(0.4, 0.035, 1.12, "#A96F49", 3.7, 0.1 + row * 0.43, 0.7));
  }
  station("shelf", ...shelf);

  // plants
  for (const [x, z, s] of [[-3.35, -2.35, 1.15], [3.1, 2.25, 0.9]]) {
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.2 * s, 0.15 * s, 0.32 * s, 24), mat("#E07F5C"));
    pot.position.set(x, 0.16 * s, z);
    pot.castShadow = true;
    group.add(pot);
    for (const [dx, dy, dz, r] of [[0, 0.52, 0, 0.23], [-0.14, 0.42, 0.05, 0.16], [0.14, 0.44, -0.04, 0.17], [0.02, 0.7, 0.02, 0.14]]) {
      group.add(ball(r * s, "#6FBF97", x + dx * s, dy * s, z + dz * s));
    }
  }
  return { group, easel, wall, monitor, hits, setHour: (hour) => sky.paint((c) => drawSky(c, hour)) };
}
