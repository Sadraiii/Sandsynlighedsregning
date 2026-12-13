import { useState } from "react";
import { Link } from "react-router-dom";
import type { ImportIssue, ImportJob, ImportSummary, JobFileResult } from "../../api";
import { countByStatus, filterResults, groupIssues, progressPct, type StatusFilter } from "../../importHelpers";

const STATUS_STYLE: Record<JobFileResult["status"], string> = {
  imported: "text-emerald-700",
  duplicate: "text-slate-500",
  unsupported: "text-amber-700",
  failed: "text-red-700",
};

const SEVERITY_STYLE: Record<ImportIssue["severity"], string> = {
  error: "border-red-200 bg-red-50 text-red-900",
  review: "border-amber-200 bg-amber-50 text-amber-900",
  info: "border-slate-200 bg-slate-50 text-slate-700",
};

export function JobProgress({ job }: { job: ImportJob }) {
  const pct = progressPct(job.done, job.total);
  const c = countByStatus(job.files);
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex justify-between text-sm">
        <span>
          {job.state === "running" ? "Importing" : job.state === "done" ? "Finished" : "Stopped with an error"}: {job.done} of {job.total} files
        </span>
        <span className="tabular-nums">{pct}%</span>
      </div>
      <div className="h-3 w-full overflow-hidden rounded bg-slate-200" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full transition-all ${job.state === "failed" ? "bg-red-600" : "bg-sky-600"}`} style={{ width: `${pct}%` }} />
      </div>
      {job.current_file && <p className="truncate text-xs text-slate-500">Current file: {job.current_file}</p>}
      <p className="text-xs text-slate-600">
        {c.imported} imported · {c.duplicate} duplicates · {c.unsupported} unsupported · {c.failed} failed ·{" "}
        {job.files.reduce((n, f) => n + f.questions, 0)} questions · {job.files.reduce((n, f) => n + f.answers, 0)} answers
      </p>
      {job.error && <p className="text-sm text-red-700">{job.error}</p>}
    </div>
  );
}

function Card({ label, value, sub, tone }: { label: string; value: number | string; sub?: string; tone?: string }) {
  return (
    <div className={`rounded-lg border p-3 ${tone ?? "border-slate-200 bg-white"}`}>
      <div className="text-xs uppercase tracking-wide text-slate-500">{label}</div>
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

/** Cards show the latest import when there is one, otherwise library totals. */
export function SummaryCards({ summary, job }: { summary: ImportSummary; job: ImportJob | null }) {
  const last = job?.summary ?? summary.last_job;
  const warn = "border-amber-300 bg-amber-50";
  const bad = "border-red-300 bg-red-50";
  return (
    <div>
      <p className="mb-2 text-xs text-slate-500">
        {last ? "Counts from the latest import; totals for the whole library underneath." : "Totals for the whole library (no import run in this session)."}
      </p>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
        <Card label="Imported" value={last ? last.imported : summary.documents} sub={last ? `${summary.documents} documents in library` : "documents"} />
        <Card label="Duplicates" value={last ? last.duplicates : "–"} sub="skipped, same bytes" />
        <Card label="Unsupported" value={last ? last.unsupported : "–"} sub="not pdf/html/txt" tone={last?.unsupported ? warn : undefined} />
        <Card label="Failed" value={last ? last.failed : summary.failed} sub={last ? "could not be read" : "open errors"} tone={(last ? last.failed : summary.failed) ? bad : undefined} />
        <Card label="Questions" value={last ? last.questions : summary.questions} sub={last ? `${summary.questions} in library` : "exam questions"} />
        <Card label="Answers" value={last ? last.answers : summary.answers} sub={last ? `${summary.answers} in library` : "official answers"} />
        <Card label="Need OCR" value={summary.needs_ocr} sub="text layer missing/partial" tone={summary.needs_ocr ? warn : undefined} />
      </div>
    </div>
  );
}

export function Disagreements({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div className="rounded-lg border-2 border-amber-400 bg-amber-50 p-3 text-amber-900">
      <p className="font-semibold">Official sources disagree ({items.length})</p>
      <p className="mb-1 text-xs">The app does not pick one. Check the cited originals before relying on these answers.</p>
      <ul className="list-disc pl-5 text-sm">
        {items.map((d) => (
          <li key={d}>{d}</li>
        ))}
      </ul>
    </div>
  );
}

const FILTERS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "imported", label: "Imported" },
  { value: "duplicate", label: "Duplicates" },
  { value: "unsupported", label: "Unsupported" },
  { value: "failed", label: "Failed" },
  { value: "with_issues", label: "With issues" },
];

export function FileResults({ files }: { files: JobFileResult[] }) {
  const [status, setStatus] = useState<StatusFilter>("all");
  const [query, setQuery] = useState("");
  const rows = filterResults(files, status, query);
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-2 text-sm">
        <select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)} className="rounded border border-slate-300 px-2 py-1" aria-label="Filter by status">
          {FILTERS.map((f) => (
            <option key={f.value} value={f.value}>
              {f.label}
            </option>
          ))}
        </select>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search file name" className="rounded border border-slate-300 px-2 py-1" />
        <span className="self-center text-xs text-slate-500">
          {rows.length} of {files.length}
        </span>
      </div>
      <div className="max-h-96 overflow-auto rounded border border-slate-200">
        <table className="w-full text-left text-xs">
          <thead className="sticky top-0 bg-slate-100 text-slate-600">
            <tr>
              <th className="px-2 py-1">File</th>
              <th className="px-2 py-1">Status</th>
              <th className="px-2 py-1 text-right">Questions</th>
              <th className="px-2 py-1 text-right">Answers</th>
              <th className="px-2 py-1">Issues</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((f) => (
              <tr key={f.path}>
                <td className="px-2 py-1 font-medium" title={f.path}>
                  {f.document_id !== null ? (
                    <Link to={`/library/${f.document_id}`} className="text-sky-700 underline decoration-dotted">
                      {f.filename}
                    </Link>
                  ) : (
                    f.filename
                  )}
                </td>
                <td className={`px-2 py-1 ${STATUS_STYLE[f.status]}`}>{f.status}</td>
                <td className="px-2 py-1 text-right tabular-nums">{f.questions || ""}</td>
                <td className="px-2 py-1 text-right tabular-nums">{f.answers || ""}</td>
                <td className="px-2 py-1">
                  {f.issues.map((i) => (
                    <div key={i}>{i}</div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function IssueGroups({ issues, onResolve, resolving }: { issues: ImportIssue[]; onResolve: (id: number) => void; resolving: Set<number> }) {
  const groups = groupIssues(issues);
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set(["info"]));
  const toggle = (key: string) =>
    setCollapsed((s) => {
      const n = new Set(s);
      if (n.has(key)) n.delete(key);
      else n.add(key);
      return n;
    });
  if (groups.length === 0) return <p className="text-sm text-emerald-700">No open import issues.</p>;
  return (
    <div className="space-y-3">
      {groups.map((g) => (
        <div key={g.severity} className={`rounded-lg border ${SEVERITY_STYLE[g.severity]}`}>
          <button type="button" onClick={() => toggle(g.severity)} className="flex w-full items-center justify-between px-3 py-2 text-left font-semibold" aria-expanded={!collapsed.has(g.severity)}>
            <span>
              {collapsed.has(g.severity) ? "▸" : "▾"} {g.severity} ({g.count} in {g.files.length} file{g.files.length === 1 ? "" : "s"})
            </span>
          </button>
          {!collapsed.has(g.severity) && (
            <div className="space-y-1 bg-white/70 px-3 pb-3">
              {g.files.map((f) => {
                const key = `${g.severity}:${f.filename}`;
                const open = !collapsed.has(key);
                return (
                  <div key={key} className="rounded border border-slate-200 bg-white text-slate-800">
                    <div className="flex items-center gap-2 px-2 py-1 text-sm">
                      <button type="button" onClick={() => toggle(key)} className="text-slate-500" aria-expanded={open} aria-label={`Toggle ${f.filename}`}>
                        {open ? "▾" : "▸"}
                      </button>
                      {f.document_id !== null ? (
                        <Link to={`/library/${f.document_id}`} className="font-medium text-sky-700 underline decoration-dotted">
                          {f.filename}
                        </Link>
                      ) : (
                        <span className="font-medium">{f.filename}</span>
                      )}
                      <span className="text-xs text-slate-500">({f.issues.length})</span>
                    </div>
                    {open && (
                      <ul className="divide-y divide-slate-100 border-t border-slate-100 text-sm">
                        {f.issues.map((i) => (
                          <li key={i.id} className="flex items-start gap-2 px-2 py-1 pl-7">
                            <span className="flex-1">{i.message}</span>
                            <button
                              type="button"
                              disabled={resolving.has(i.id)}
                              onClick={() => onResolve(i.id)}
                              className="shrink-0 rounded px-2 text-xs text-slate-600 ring-1 ring-slate-300 hover:bg-emerald-50 hover:text-emerald-800 disabled:opacity-50"
                            >
                              Mark resolved
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
