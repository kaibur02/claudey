import { useEffect, useRef, useState } from "react";
import { mutate, type GalleryItem, type Message } from "../api";

const when = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export function Inbox({ messages, artifacts, name, onOpen, onChanged }: {
  messages: Message[]; artifacts: GalleryItem[]; name: string;
  onOpen(id: string): void; onChanged(): void;
}) {
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const key = useRef(crypto.randomUUID()); // kept until the send succeeds, so a retry cannot duplicate

  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [messages.length]);
  // Showing the inbox in a visible tab is reading it.
  useEffect(() => {
    if (document.visibilityState !== "visible") return;
    const unread = messages.filter((m) => m.role === "creature" && !m.readAt);
    if (unread.length) void Promise.all(unread.map((m) => mutate("POST", `/v1/messages/${m.id}/read`))).then(onChanged);
  }, [messages]);

  const submit = async (event?: React.FormEvent) => {
    event?.preventDefault();
    if (!draft.trim() || sending) return;
    setSending(true);
    const sent = draft;
    try {
      await mutate("POST", "/v1/messages", { body: sent }, { "Idempotency-Key": key.current });
      key.current = crypto.randomUUID();
      setDraft((current) => (current === sent ? "" : current)); // keep anything typed meanwhile
      setError("");
      onChanged();
    } catch (problem) {
      setError(`Not sent: ${(problem as Error).message}`);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="inbox">
      <div className="scroll messages">
        {!messages.length && <p className="empty">Say hello. {name} also leaves notes here when he makes something.</p>}
        {messages.map((message) => (
          <div key={message.id} className={`bubble ${message.role}`}>
            <p>{message.body}</p>
            {message.artifactIds.map((id) => (
              <button key={id} className="chip" onClick={() => onOpen(id)}>
                Open “{artifacts.find((a) => a.id === id)?.title ?? "it"}”
              </button>
            ))}
            <small>
              {when(message.at)}
              {message.role === "owner" && ` · ${message.status === "queued" ? "waiting for a reply" : message.status === "deferred" ? "he will reply when he is running again" : message.status}`}
            </small>
          </div>
        ))}
        <div ref={end} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <form className="composer" onSubmit={submit}>
        <textarea aria-label={`Message ${name}`} placeholder={`Write to ${name}…`} value={draft} maxLength={2000} rows={2}
          onChange={(e) => { setDraft(e.target.value); key.current = crypto.randomUUID(); }}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void submit(); } }} />
        <button className="primary" disabled={!draft.trim() || sending}>Send</button>
      </form>
    </div>
  );
}
