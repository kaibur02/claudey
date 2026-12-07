import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import modelUrl from "../../../../assets/character/claudey.glb?url";
import faceData from "../../../../assets/character/faces.json";
import type { CreaturePose } from "../api";

type FaceOp =
  | { t: "oval"; cx: number; cy: number; rx: number; ry: number; c: string; a: number }
  | { t: "line"; pts: number[][]; w: number; c: string }
  | { t: "fill"; pts: number[][]; c: string };

const FACES = faceData.faces as unknown as Record<string, FaceOp[]>;
const BLINKS = new Set(["content", "curious", "thoughtful", "surprised"]);
const FACE_PX = 512;
// A representative phase per clip, held still when motion is reduced.
const STILL: Record<string, number> = { wave: 0.12, cheer: 0.28, think: 0.5, work: 0.1, sit: 0.2, rest: 1.0 };

function drawFace(context: CanvasRenderingContext2D, name: string) {
  const k = FACE_PX;
  context.globalAlpha = 1;
  context.fillStyle = "#FFF1E0";
  context.fillRect(0, 0, k, k);
  context.lineCap = "round";
  context.lineJoin = "round";
  for (const op of FACES[name] ?? FACES.content) {
    context.globalAlpha = op.t === "oval" ? op.a : 1;
    context.fillStyle = context.strokeStyle = op.c;
    context.beginPath();
    if (op.t === "oval") {
      context.ellipse(op.cx * k, op.cy * k, op.rx * k, op.ry * k, 0, 0, Math.PI * 2);
      context.fill();
      continue;
    }
    op.pts.forEach(([x, y], i) => (i ? context.lineTo(x * k, y * k) : context.moveTo(x * k, y * k)));
    if (op.t === "fill") context.fill();
    else { context.lineWidth = op.w * k; context.stroke(); }
  }
}

export class Creature {
  readonly group = new THREE.Group();
  private mixer: THREE.AnimationMixer | null = null;
  private actions = new Map<string, THREE.AnimationAction>();
  private current = "";
  private pose: CreaturePose | null = null;
  private fins = new Map<string, THREE.MeshStandardMaterial>();
  private faceContext: CanvasRenderingContext2D;
  private faceTexture: THREE.CanvasTexture;
  private shownFace = "";
  private nextBlink = 3;
  private time = 0;
  private placed = false;

  constructor() {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = FACE_PX;
    this.faceContext = canvas.getContext("2d")!;
    this.faceTexture = new THREE.CanvasTexture(canvas);
    this.faceTexture.flipY = false; // glTF UV convention
    this.faceTexture.colorSpace = THREE.SRGBColorSpace;
    this.faceTexture.anisotropy = 4;
    this.face("content");
  }

  async load(): Promise<void> {
    const gltf = await new GLTFLoader().loadAsync(modelUrl);
    gltf.scene.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      mesh.castShadow = true;
      mesh.frustumCulled = false; // skinned bounds do not follow the pose
      const material = mesh.material as THREE.MeshStandardMaterial;
      if (material.name === "face_screen") {
        material.map = this.faceTexture;
        material.emissiveMap = this.faceTexture;
        material.emissive.set("#ffffff");
        material.emissiveIntensity = 0.42;
        material.color.set("#bdbdbd");
        material.needsUpdate = true;
      } else if (material.name.startsWith("fin_")) {
        this.fins.set(material.name.slice(4), material);
      }
    });
    this.mixer = new THREE.AnimationMixer(gltf.scene);
    for (const clip of gltf.animations) this.actions.set(clip.name, this.mixer.clipAction(clip));
    this.group.add(gltf.scene);
    this.play("idle");
  }

  setPose(pose: CreaturePose) { this.pose = pose; }

  private face(name: string) {
    if (name === this.shownFace) return;
    this.shownFace = name;
    drawFace(this.faceContext, name);
    this.faceTexture.needsUpdate = true;
  }

  private play(name: string) {
    const next = this.actions.get(name);
    if (!next || name === this.current) return;
    const previous = this.actions.get(this.current);
    next.reset().fadeIn(0.25).play();
    previous?.fadeOut(0.25);
    this.current = name;
  }

  update(dt: number, camera: THREE.Camera, reducedMotion: boolean) {
    const pose = this.pose;
    if (!pose || !this.mixer) return;
    this.time += dt;
    const clip = pose.gesture ?? pose.activity;
    this.play(reducedMotion && clip === "walk" ? "idle" : clip);

    // Position: smooth between the daemon's 10 Hz samples. Reduced motion jumps once he has arrived.
    const target = new THREE.Vector3(pose.x, 0, pose.z);
    const walking = pose.activity === "walk";
    if (!this.placed || this.group.position.distanceTo(target) > 1.5 || (reducedMotion && !walking)) {
      this.group.position.copy(target);
      this.placed = true;
    } else if (!reducedMotion) {
      this.group.position.lerp(target, 1 - Math.exp(-dt * 12));
    }
    let heading = pose.heading;
    if (pose.gesture === "wave" || pose.gesture === "cheer") {
      heading = Math.atan2(camera.position.x - this.group.position.x, camera.position.z - this.group.position.z);
    }
    const turn = Math.atan2(Math.sin(heading - this.group.rotation.y), Math.cos(heading - this.group.rotation.y));
    this.group.rotation.y += reducedMotion ? turn : turn * (1 - Math.exp(-dt * 9));

    if (reducedMotion) {
      this.mixer.update(1); // finish fades
      const action = this.actions.get(this.current);
      if (action) action.time = STILL[this.current] ?? 0;
      this.mixer.update(0);
    } else {
      this.mixer.update(dt);
    }

    let expression: string = pose.expression;
    if (!reducedMotion && BLINKS.has(expression)) {
      if (this.time > this.nextBlink + 0.13) this.nextBlink = this.time + 2.5 + Math.random() * 4;
      else if (this.time > this.nextBlink) expression = "blink";
    }
    this.face(expression);

    // The fin of the provider doing the thinking glows.
    for (const [provider, material] of this.fins) {
      const active = pose.activeRoute === provider;
      material.emissive.copy(material.color);
      material.emissiveIntensity = active ? (reducedMotion ? 0.55 : 0.4 + 0.3 * Math.sin(this.time * 4)) : 0.0;
    }
  }
}
