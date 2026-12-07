import type { CreaturePose, WorldEvent } from "./api";

interface Handlers {
  cursor(): { epoch: string; seq: number };
  pose(pose: CreaturePose): void;
  events(events: WorldEvent[]): void;
  resync(): Promise<void>;
  connection(connected: boolean): void;
}

const HEARTBEAT_MS = 5000;

function tabId(): string {
  let id = sessionStorage.getItem("claudey-tab");
  if (!id) sessionStorage.setItem("claudey-tab", (id = crypto.randomUUID()));
  return id;
}

/** The live feed. One presence lease per tab; hidden tabs give theirs up. */
export function connectLive(handlers: Handlers): () => void {
  let socket: WebSocket | null = null;
  let closed = false;
  let delay = 500;
  let seen = 0;
  const id = tabId();

  const send = (message: object) => { if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message)); };
  const presence = () => send({ type: "presence", tabId: id, visible: document.visibilityState === "visible" });
  const subscribe = () => {
    const cursor = handlers.cursor();
    seen = cursor.seq;
    send({ type: "subscribe", epoch: cursor.epoch, afterSeq: cursor.seq });
  };

  const open = () => {
    if (closed) return;
    socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/v1/live`);
    socket.onopen = () => { delay = 500; handlers.connection(true); subscribe(); presence(); };
    socket.onmessage = (raw) => {
      const message = JSON.parse(raw.data);
      if (message.type === "pose") handlers.pose(message.pose);
      else if (message.type === "events") {
        const fresh = (message.events as WorldEvent[]).filter((e) => e.seq > seen);
        if (!fresh.length) return;
        if (fresh[0].seq !== seen + 1) void handlers.resync().then(subscribe);
        else { seen = fresh[fresh.length - 1].seq; handlers.events(fresh); }
      } else if (message.type === "resync") void handlers.resync().then(subscribe);
    };
    socket.onclose = () => {
      handlers.connection(false);
      if (!closed) setTimeout(() => void handlers.resync().catch(() => {}).finally(open), delay);
      delay = Math.min(delay * 2, 10_000);
    };
  };

  const heartbeat = setInterval(() => { if (document.visibilityState === "visible") presence(); }, HEARTBEAT_MS);
  const visibility = () => {
    presence();
    if (document.visibilityState === "visible") void handlers.resync();
  };
  document.addEventListener("visibilitychange", visibility);
  open();
  return () => {
    closed = true;
    clearInterval(heartbeat);
    document.removeEventListener("visibilitychange", visibility);
    socket?.close();
  };
}
