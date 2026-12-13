import { useCallback, useEffect, useState } from "react";
import { readinessApi, type ReadinessCheck, type ReadinessReport, type ReadinessStatus } from "../api";
import { ErrorNote, Panel } from "../components/ui";
import { formatDetail, reportFilename, STATUS_LABEL } from "../readiness";

const BADGE: Record<ReadinessStatus, string> = {
  ok: "bg-emerald-600 text-white",
  warn: "bg-amber-400 text-amber-950",
  fail: "bg-red-600 text-white",
};

function StatusBadge({ status }: { status: ReadinessStatus }) {
  return (
    <span className={`inline-block w-16 rounded px-2 py-0.5 text-center text-xs font-semibold ${BADGE[status]}`}>
      {STATUS_LABEL[status]}
    </span>
  );
}

function CheckRow({ check }: { check: ReadinessCheck }) {
  const entries = Object.entries(check.details).filter(
    ([, v]) => v !== null && v !== "" && !(Array.isArray(v) && v.length === 0) &&
      !(typeof v === "object" && !Array.isArray(v) && Object.keys(v as object).length === 0),
  );
  return (
    <li className="border-b border-slate-100 py-3 last:border-0">
      <div className="flex items-start gap-3">
        <StatusBadge status={check.status} />
        <div className="min-w-0 flex-1">
          <div className="font-medium">{check.label}</div>
          <div className="text-sm text-slate-700">{check.message}</div>
          {entries.length > 0 && (
            <details className="mt-1 text-xs text-slate-600" open={check.status !== "ok"}>
              <summary className="cursor-pointer select-none text-slate-500">Details</summary>
              <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
                {entries.map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="font-mono text-slate-500">{k}</dt>
                    <dd className="whitespace-pre-wrap break-all font-mono">{formatDetail(v)}</dd>
                  </div>
                ))}
              </dl>
            </details>
          )}
        </div>
      </div>
    </li>
  );
}

/** Pre-exam readiness: every offline check with its result, a full hash check and a printable report. */
export default function ReadinessPage() {
  const [report, setReport] = useState<ReadinessReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState<"fast" | "full" | null>(null);
  const [saveNote, setSaveNote] = useState<string | null>(null);

  const run = useCallback((full: boolean) => {
    setRunning(full ? "full" : "fast");
    setError(null);
    readinessApi.readiness(full).then(
      (r) => {
        setReport(r);
        setRunning(null);
      },
      (e: unknown) => {
        setError(String(e instanceof Error ? e.message : e));
        setRunning(null);
      },
    );
  }, []);

  useEffect(() => run(false), [run]);

  const save = async () => {
    setSaveNote(null);
    try {
      const md = await readinessApi.reportMarkdown(report?.full ?? false);
      const url = URL.createObjectURL(new Blob([md], { type: "text/markdown" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = reportFilename(report?.generated_at ?? new Date().toISOString());
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setSaveNote(`Saved ${a.download}`);
    } catch (e: unknown) {
      setSaveNote(`Could not save the report: ${e instanceof Error ? e.message : String(e)}`);
    }
  };

  const s = report?.summary;
  return (
    <div className="space-y-4">
      <Panel
        title="Pre-exam readiness"
        right={
          <div className="flex gap-2">
            <button
              type="button"
              disabled={running !== null}
              onClick={() => run(true)}
              className="rounded bg-sky-700 px-3 py-1 text-sm text-white hover:bg-sky-800 disabled:opacity-50"
            >
              {running === "full" ? "Verifying hashes…" : "Run full check (verify file hashes)"}
            </button>
            <button
              type="button"
              disabled={!report || running !== null}
              onClick={() => void save()}
              className="rounded border border-slate-300 px-3 py-1 text-sm hover:bg-slate-50 disabled:opacity-50"
            >
              Save report
            </button>
          </div>
        }
      >
        <p className="mb-3 text-sm text-slate-600">
          Run this the evening before the exam, with the internet switched off. Fix every <b>Fail</b>; a{" "}
          <b>Warning</b> means a feature is limited but the archive still works.
        </p>
        {error && <ErrorNote error={error} />}
        {running === "fast" && !report && <p className="text-sm text-slate-500">Checking…</p>}
        {report && s && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <StatusBadge status={report.status} />
            <span>
              {s.ok} ok · {s.warn} warnings · {s.fail} failures
            </span>
            <span className="text-slate-500">
              {report.full ? "Full check (file hashes verified)" : "Fast check"} at {report.generated_at} · version{" "}
              {report.app_version} · {report.network.count} network attempts blocked
            </span>
          </div>
        )}
        {saveNote && <p className="mt-2 text-xs text-slate-600">{saveNote}</p>}
      </Panel>
      {report && (
        <Panel title="Checks">
          <ul>
            {report.checks.map((c) => (
              <CheckRow key={c.id} check={c} />
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
