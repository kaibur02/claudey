import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import type { CreaturePose, RoomMap, Settings } from "../api";
import { Creature } from "./creature";
import { buildRoom, type Room, type Spot } from "./room";

export interface SceneProps {
  pose: { current: CreaturePose | null };
  map: RoomMap;
  character: string;
  easel: string | null;
  wall: string | null;
  screenText: string;
  quality: Settings["display"]["quality"];
  reducedMotion: boolean;
  onInspect(spot: Spot): void;
  fallback: React.ReactNode;
}

function loadImage(screen: Room["easel"], url: string | null, empty: string) {
  screen.canvas.dataset.url = url ?? "";
  if (!url) {
    screen.paint((c) => { c.fillStyle = empty; c.fillRect(0, 0, 800, 600); });
    return;
  }
  const image = new Image();
  image.onload = () => { if (screen.canvas.dataset.url === url) screen.paint((c) => c.drawImage(image, 0, 0, 800, 600)); };
  image.src = url;
}

function drawMonitor(room: Room, text: string) {
  room.monitor.paint((c) => {
    c.fillStyle = text ? "#FFF9F0" : "#3A2D40";
    c.fillRect(0, 0, 640, 440);
    if (!text) {
      c.fillStyle = "#FF9E77";
      c.font = "700 64px 'Nunito Variable', sans-serif";
      c.textAlign = "center";
      c.fillText("^ ‿ ^", 320, 240);
      c.textAlign = "left";
      return;
    }
    c.fillStyle = "#FF9E77";
    c.fillRect(0, 0, 640, 34);
    c.fillStyle = "#4A2418";
    c.font = "600 30px 'Nunito Variable', sans-serif";
    const lines = text.split("\n").flatMap((line) => line.match(/.{1,38}(\s|$)|.{1,38}/g) ?? [""]);
    lines.slice(-9).forEach((line, i) => c.fillText(line.replace(/^#\s*/, ""), 26, 80 + i * 42));
  });
}

export function Scene(props: SceneProps) {
  const host = useRef<HTMLDivElement>(null);
  const latest = useRef(props);
  latest.current = props;
  const roomRef = useRef<Room | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const element = host.current!;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    } catch {
      setFailed(true);
      return;
    }
    renderer.shadowMap.type = THREE.PCFShadowMap;
    element.appendChild(renderer.domElement);
    renderer.domElement.setAttribute("role", "img");
    renderer.domElement.setAttribute("aria-label", "Claudey's room");

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 80);
    const room = buildRoom(latest.current.map);
    roomRef.current = room;
    const creature = new Creature(latest.current.character);
    creature.group.userData.spot = "creature";
    scene.add(room.group, creature.group, new THREE.HemisphereLight("#FFFBF5", "#E2B79A", 2.1));
    const sun = new THREE.DirectionalLight("#FFF0DC", 1.35);
    sun.position.set(2.5, 5, 3.5);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    const [minX, minZ, maxX, maxZ] = room.extent;
    const centre = new THREE.Vector3((minX + maxX) / 2, 0, (minZ + maxZ) / 2);
    const halfWidth = (maxX - minX) / 2;
    const halfDepth = (maxZ - minZ) / 2;
    const reach = Math.max(halfWidth, halfDepth) + 1;
    sun.position.add(centre);
    sun.target.position.copy(centre);
    scene.add(sun.target);
    Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 1, far: 14 + reach });
    sun.shadow.radius = 4;
    scene.add(sun);
    let disposed = false;
    creature.load().then(
      () => { element.dataset.creature = "ready"; },
      (error) => { console.error("could not load the creature model", error); element.dataset.creature = "failed"; },
    );

    const target = new THREE.Vector3(centre.x, 0.62, centre.z - 0.35);
    const view = new THREE.Vector3(0, 0.46, 0.89);
    let sway = 0;
    const frame = () => {
      const width = element.clientWidth || 1;
      const height = element.clientHeight || 1;
      camera.aspect = width / height;
      // Keep every area in view, also on narrow windows.
      const spread = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
      const distance = Math.max((halfDepth - 0.5) / spread, (halfWidth + 0.25) / (spread * camera.aspect));
      camera.position.copy(view).applyAxisAngle(THREE.Object3D.DEFAULT_UP, sway).multiplyScalar(distance).add(target);
      camera.lookAt(target);
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
      // Where each clickable thing sits on screen, for tests (the canvas has no elements to aim at).
      camera.updateMatrixWorld();
      element.dataset.spots = JSON.stringify(Object.fromEntries(room.hits.map((hit) => {
        const at = new THREE.Box3().setFromObject(hit).getCenter(new THREE.Vector3()).project(camera);
        return [hit.userData.spot, [Math.round(((at.x + 1) / 2) * width), Math.round(((1 - at.y) / 2) * height)]];
      })));
    };
    const quality = () => {
      const q = latest.current.quality;
      renderer.setPixelRatio(q === "high" ? Math.min(devicePixelRatio, 2) : 1);
      renderer.shadowMap.enabled = q !== "low";
      frame();
    };
    const observer = new ResizeObserver(frame);
    observer.observe(element);
    quality();
    let shownQuality = latest.current.quality;

    const timer = new THREE.Timer();
    timer.connect(document);
    let pending = 0;
    let skipped = 0;
    const loop = (time: number) => {
      if (disposed) return;
      pending = requestAnimationFrame(loop);
      timer.update(time);
      skipped += Math.min(timer.getDelta(), 0.1);
      if (latest.current.quality === "low" && skipped < 1 / 31) return;
      if (shownQuality !== latest.current.quality) { shownQuality = latest.current.quality; quality(); }
      if (latest.current.pose.current) creature.setPose(latest.current.pose.current);
      creature.update(skipped, camera, latest.current.reducedMotion);
      skipped = 0;
      renderer.render(scene, camera);
    };
    pending = requestAnimationFrame(loop);

    const ray = new THREE.Raycaster();
    const pick = (event: MouseEvent): Spot | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      const point = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
      ray.setFromCamera(point, camera);
      let object: THREE.Object3D | null = ray.intersectObjects([creature.group, ...room.hits], true)[0]?.object ?? null;
      while (object && !object.userData.spot) object = object.parent;
      return (object?.userData.spot as Spot) ?? null;
    };
    const move = (event: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      if (!latest.current.reducedMotion) { sway = ((event.clientX - rect.left) / rect.width - 0.5) * 0.16; frame(); }
      renderer.domElement.style.cursor = pick(event) ? "pointer" : "default";
    };
    // "click", not "pointerup": on a phone the tap would otherwise carry on into the window that opens.
    const click = (event: MouseEvent) => { const spot = pick(event); if (spot) latest.current.onInspect(spot); };
    renderer.domElement.addEventListener("pointermove", move);
    renderer.domElement.addEventListener("click", click);
    const hourly = setInterval(() => room.setHour(new Date().getHours()), 10 * 60_000);

    return () => {
      disposed = true;
      cancelAnimationFrame(pending);
      clearInterval(hourly);
      observer.disconnect();
      timer.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      roomRef.current = null;
    };
  }, [props.map.version, props.character]);

  useEffect(() => { if (roomRef.current) loadImage(roomRef.current.easel, props.easel, "#FFFDF8"); }, [props.easel, props.map.version, props.character]);
  useEffect(() => { if (roomRef.current) loadImage(roomRef.current.wall, props.wall, "#F3E7DA"); }, [props.wall, props.map.version, props.character]);
  useEffect(() => {
    if (roomRef.current) void document.fonts.ready.then(() => roomRef.current && drawMonitor(roomRef.current, props.screenText));
  }, [props.screenText, props.map.version, props.character]);

  return <div className="scene" ref={host}>{failed && <div className="no-webgl">{props.fallback}</div>}</div>;
}
