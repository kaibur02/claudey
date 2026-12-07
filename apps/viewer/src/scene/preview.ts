// Pictures of arrangements, drawn with the same code as the real room, so they cannot differ from it.
// One small renderer is shared and nothing is stored.
import * as THREE from "three";
import type { RoomMap } from "../api";
import { buildRoom } from "./room";

let renderer: THREE.WebGLRenderer | null | undefined;
const cache = new Map<string, string>();

function dispose(object: THREE.Object3D) {
  object.traverse((node) => {
    const mesh = node as THREE.Mesh;
    mesh.geometry?.dispose();
    for (const material of mesh.material ? [mesh.material].flat() : []) {
      (material as THREE.MeshStandardMaterial).map?.dispose();
      material.dispose();
    }
  });
}

/** A data URL of the room, or null where 3D is not available. */
export function preview(id: string, map: RoomMap, width = 640, height = 440): string | null {
  const key = `${id}:${width}:${JSON.stringify(map).length}`;
  const known = cache.get(key);
  if (known) return known;
  if (renderer === undefined) {
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFShadowMap;
    } catch {
      renderer = null;
    }
  }
  if (!renderer) return null;
  renderer.setSize(width, height, false);
  const room = buildRoom(map);
  const scene = new THREE.Scene();
  scene.add(room.group);
  scene.add(new THREE.HemisphereLight("#FFF6EC", "#C9A58C", 1.7));
  const sun = new THREE.DirectionalLight("#FFE9CF", 1.5);
  sun.position.set(3, 7, 5);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -6, right: 6, top: 6, bottom: -6 });
  scene.add(sun);
  const [x0, z0, x1, z1] = room.extent;
  const camera = new THREE.PerspectiveCamera(30, width / height, 0.1, 80);
  const target = new THREE.Vector3((x0 + x1) / 2, 0.5, (z0 + z1) / 2);
  const spread = Math.tan(THREE.MathUtils.degToRad(15));
  const distance = Math.max(((z1 - z0) / 2) / spread, ((x1 - x0) / 2 + 0.2) / (spread * camera.aspect));
  camera.position.set(0.12, 0.62, 0.78).normalize().multiplyScalar(distance).add(target);
  camera.lookAt(target);
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL("image/png");
  dispose(scene);
  cache.set(key, url);
  return url;
}
