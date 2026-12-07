import { useEffect, useState } from "react";
import { get, mutate, type Run } from "../api";

interface Status {
  version: string; lastTickAt: string | null; lastError: string | null; lastSavedAt: string;
  backupAgeSec: number | null; backups: number; failedRuns: number; diskBytes: number; degraded: string | null;
}

const ago = (seconds: number) => seconds < 90 ? `${Math.round(seconds)} s ago` : seconds < 5400 ? `${Math.round(seconds / 60)} min ago` : `${Math.round(seconds / 3600)} h ago`;

export function Activity({ version }: { version: number }) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [note, setNote] = useState("");
  const load = () => {
    void get<{ runs: Run[] }>("/v1/runs?limit=60").then((r) => setRuns(r.runs));
    void get<Status>("/v1/status").then(setStatus);
  };
  useEffect(load, [version]);

  return (
    <div className="scroll">
      {status && (
        <dl className="facts">
          <dt>Last saved</dt><dd>{new Date(status.lastSavedAt).toLocaleTimeString()}</dd>
          <dt>Backups</dt><dd>{status.backups} kept{status.backupAgeSec === null ? "" : `, newest ${ago(status.backupAgeSec)}`}</dd>
          <dt>Disk used</dt><dd>{(status.diskBytes / 1e6).toFixed(1)} MB</dd>
          <dt>Failed runs</dt><dd>{status.failedRuns}</dd>
          <dt>Version</dt><dd>{status.version}{status.lastError ? ` · last error ${status.lastError}` : ""}</dd>
        </dl>
      )}
      <p>
        <button onClick={() => void mutate<{ name: string }>("POST", "/v1/backups").then((r) => { setNote(`Saved ${r.name}`); load(); }, (e) => setNote(e.message))}>Back up now</button>
        <span role="status"> {note}</span>
      </p>
      <h3>Recent runs</h3>
      <ul className="list runs">
        {runs.map((run) => (
          <li key={run.id}>
            <div>
              <strong>{run.role.replace("_", " ")}</strong> · {run.reason}
              <small>
                {new Date(run.at).toLocaleTimeString()} · {run.route} · {run.status} · {run.durationMs} ms ·
                cost {run.usage.costSource === "local" ? "none (local)"
                  : run.usage.costMicros === null ? "not reported" : `about $${(run.usage.costMicros / 1e6).toFixed(4)}`}
              </small>
              {run.sent && (
                <small>Sent: {run.sent.categories.map((c) => c.replaceAll("_", " ")).join(", ")} ({(run.sent.bytes / 1000).toFixed(1)} KB)</small>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
