import { type FormEvent, useState } from "react";
import { api, type ImportResult } from "../api";
import { ErrorNote, Panel } from "../components/ui";
import { useAsync } from "../useAsync";

export default function ImportPage() {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const issues = useAsync(() => api.issues(), [reload]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!path.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.importPaths([path.trim()]));
      setReload((n) => n + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <Panel title="Import files or a folder">
        <form onSubmit={submit} className="flex gap-2">
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="C:\Users\you\Documents\DTU-02405\sources"
            className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
          />
          <button disabled={busy} className="rounded bg-sky-700 px-4 py-1.5 text-sm font-medium text-white disabled:opacity-50">
            {busy ? "Importing…" : "Import"}
          </button>
        </form>
        <p className="mt-2 text-xs text-slate-500">
          Files are copied into the app's read-only store. Re-importing the same files is safe; identical files are skipped.
        </p>
        {error && <ErrorNote error={error} />}
        {result && (
          <p className="mt-3 text-sm">
            Imported {result.imported} files ({result.duplicates} already present, {result.unsupported} unsupported,{" "}
            {result.failed} failed): {result.questions} exam questions and {result.answers} official answers.
          </p>
        )}
        {result?.disagreements.map((d) => (
          <p key={d} className="text-sm text-amber-800">
            {d}
          </p>
        ))}
      </Panel>
      <Panel title={`Indexing report (${issues.data?.length ?? 0} open items)`}>
        {issues.error && <ErrorNote error={issues.error} />}
        <ul className="divide-y divide-slate-100 text-sm">
          {(issues.data ?? []).map((i) => (
            <li key={i.id} className="py-1">
              <span className={i.severity === "error" ? "text-red-700" : i.severity === "review" ? "text-amber-700" : "text-slate-500"}>
                {i.severity}
              </span>{" "}
              <span className="font-medium">{i.filename}</span>: {i.message}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
