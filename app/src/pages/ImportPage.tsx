import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ImportJob, type ImportPreview, importApi } from "../api";
import { mergePaths, pathKey } from "../importHelpers";
import { Disagreements, FileResults, IssueGroups, JobProgress, SummaryCards } from "../components/import/Report";
import { DropOverlay, PreviewTable, Staging } from "../components/import/Staging";
import { saveBlob, useFileDrop } from "../components/import/tauri";
import { ErrorNote, Panel } from "../components/ui";
import { useAsync } from "../useAsync";

const POLL_MS = 500;
const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function ImportPage() {
  const [staged, setStaged] = useState<string[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [reload, setReload] = useState(0);
  const [resolving, setResolving] = useState<Set<number>>(new Set());
  const running = job?.state === "running";

  const summary = useAsync(() => importApi.summary(), [reload]);
  const issues = useAsync(() => api.issues(), [reload]);

  const add = useCallback((paths: string[]) => {
    setNote(null);
    setStaged((s) => mergePaths(s, paths));
  }, []);
  const drag = useFileDrop(add, () =>
    setNote("The browser did not reveal where the dropped files are on disk. Type the folder path below, or use the desktop app for drag and drop."),
  );

  // Preview whatever is staged (no import yet). Ignore responses for superseded lists.
  useEffect(() => {
    if (staged.length === 0) {
      setPreview(null);
      return;
    }
    let live = true;
    setPreviewing(true);
    importApi.preview(staged).then(
      (p) => live && (setPreview(p), setError(null), setPreviewing(false)),
      (e: unknown) => live && (setPreview(null), setError(msg(e)), setPreviewing(false)),
    );
    return () => {
      live = false;
    };
  }, [staged]);

  // Pick up the latest job on load (e.g. after navigating away mid-import).
  useEffect(() => {
    importApi.latestJob().then((j) => j && setJob(j), () => undefined);
  }, []);

  // Poll while a job runs.
  const jobId = job?.state === "running" ? job.id : null;
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!jobId) return;
    let live = true;
    const tick = async () => {
      try {
        const j = await importApi.job(jobId);
        if (!live) return;
        setJob(j);
        setError(null);
        if (j.state === "running") timer.current = window.setTimeout(tick, POLL_MS);
        else setReload((n) => n + 1);
      } catch (e) {
        // The backend may be briefly busy; keep polling and show the error until it answers again.
        if (!live) return;
        setError(msg(e));
        timer.current = window.setTimeout(tick, POLL_MS * 4);
      }
    };
    timer.current = window.setTimeout(tick, POLL_MS);
    return () => {
      live = false;
      window.clearTimeout(timer.current);
    };
  }, [jobId]);

  async function start() {
    setError(null);
    try {
      const j = await importApi.startJob(staged);
      setJob(j);
      setStaged([]);
      if (j.state !== "running") setReload((n) => n + 1);
    } catch (e) {
      setError(msg(e).startsWith("409") ? "Another import is still running; wait for it to finish." : msg(e));
    }
  }

  async function resolve(id: number) {
    setResolving((s) => new Set(s).add(id));
    try {
      await importApi.resolveIssue(id);
      setReload((n) => n + 1);
    } catch (e) {
      setError(msg(e));
    } finally {
      setResolving((s) => {
        const n = new Set(s);
        n.delete(id);
        return n;
      });
    }
  }

  async function exportCsv() {
    try {
      saveBlob(await importApi.reportCsv(), `import-report-${new Date().toISOString().slice(0, 10)}.csv`);
    } catch (e) {
      setError(msg(e));
    }
  }

  const toImport = staged.length;
  const newFiles = preview ? preview.totals.new : 0;
  const disagreements = job?.state !== "running" && job?.disagreements.length ? job.disagreements : (summary.data?.disagreements ?? []);

  return (
    <div className="space-y-4">
      {drag === "dragging" && <DropOverlay />}
      <Panel title="Import files or folders">
        <Staging
          paths={staged}
          busy={running}
          note={note}
          onAdd={add}
          onRemove={(p) => setStaged((s) => s.filter((x) => pathKey(x) !== pathKey(p)))}
          onClear={() => setStaged([])}
          onError={setError}
        />
        {error && (
          <div className="mt-3">
            {/^4\d\d:/.test(error) ? (
              <p className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error.replace(/^\d+: /, "")}</p>
            ) : (
              <ErrorNote error={error} />
            )}
          </div>
        )}
        {staged.length > 0 && (
          <div className="mt-3 space-y-3">
            {previewing && !preview && <p className="text-sm text-slate-500">Scanning…</p>}
            {preview && <PreviewTable preview={preview} />}
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={start}
                disabled={running || previewing || !preview || preview.totals.files === 0}
                className="rounded bg-sky-700 px-4 py-1.5 text-sm font-medium text-white disabled:opacity-50"
              >
                Import {toImport} item{toImport === 1 ? "" : "s"}
              </button>
              <span className="text-xs text-slate-500">
                {preview && `${newFiles} new file${newFiles === 1 ? "" : "s"} will be added. `}
                Files are copied into the app's read-only store. Identical files are skipped, so re-importing is safe.
              </span>
            </div>
          </div>
        )}
        {job && (
          <div className="mt-4 border-t border-slate-100 pt-3">
            <JobProgress job={job} />
          </div>
        )}
      </Panel>

      <Disagreements items={disagreements} />

      <Panel
        title="Indexing report"
        right={
          <button type="button" onClick={exportCsv} className="rounded px-2 py-1 text-xs font-medium text-sky-800 ring-1 ring-sky-300 hover:bg-sky-50">
            Export report (CSV)
          </button>
        }
      >
        {summary.error && <ErrorNote error={summary.error} />}
        {summary.data && <SummaryCards summary={summary.data} job={job} />}
      </Panel>

      {job && job.files.length > 0 && (
        <Panel title={`Files in the latest import (${job.files.length})`}>
          <FileResults files={job.files} />
        </Panel>
      )}

      <Panel title={`Open issues (${issues.data?.length ?? 0})`}>
        {issues.error && <ErrorNote error={issues.error} />}
        {issues.data && <IssueGroups issues={issues.data} onResolve={resolve} resolving={resolving} />}
      </Panel>
    </div>
  );
}
