// Pure helpers for the import page (unit-tested in importHelpers.test.ts).
import type { FileStatus, ImportIssue, JobFileResult } from "./api";

/** Comparison key for a path: trailing separators dropped; case-insensitive for Windows-style paths. */
export function pathKey(path: string): string {
  const p = path.trim().replace(/[\\/]+$/, "");
  const windows = /^[a-zA-Z]:/.test(p) || p.includes("\\");
  return windows ? p.replace(/\//g, "\\").toLowerCase() : p;
}

/** Append `incoming` to `existing`, skipping blanks and paths already present (in either list). */
export function mergePaths(existing: string[], incoming: string[]): string[] {
  const seen = new Set(existing.map(pathKey));
  const out = [...existing];
  for (const raw of incoming) {
    const p = raw.trim();
    if (!p) continue;
    const k = pathKey(p);
    if (seen.has(k)) continue;
    seen.add(k);
    out.push(p);
  }
  return out;
}

/** Last path segment, for display. */
export function baseName(path: string): string {
  const parts = path.replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export const SEVERITIES: ImportIssue["severity"][] = ["error", "review", "info"];

export interface IssueFileGroup {
  filename: string;
  document_id: number | null;
  issues: ImportIssue[];
}

export interface IssueSeverityGroup {
  severity: ImportIssue["severity"];
  count: number;
  files: IssueFileGroup[];
}

/** Group open issues by severity (error, review, info; empty groups dropped), then by file name (sorted). */
export function groupIssues(issues: ImportIssue[]): IssueSeverityGroup[] {
  const out: IssueSeverityGroup[] = [];
  for (const severity of SEVERITIES) {
    const of = issues.filter((i) => i.severity === severity);
    if (of.length === 0) continue;
    const byFile = new Map<string, IssueFileGroup>();
    for (const i of of) {
      const g = byFile.get(i.filename) ?? { filename: i.filename, document_id: null, issues: [] };
      g.issues.push(i);
      if (g.document_id === null && i.document_id !== null) g.document_id = i.document_id;
      byFile.set(i.filename, g);
    }
    const files = [...byFile.values()].sort((a, b) => a.filename.localeCompare(b.filename));
    out.push({ severity, count: of.length, files });
  }
  return out;
}

export type StatusFilter = FileStatus | "all" | "with_issues";

/** Per-file results filtered by status and a case-insensitive file name search. */
export function filterResults(files: JobFileResult[], status: StatusFilter, query: string): JobFileResult[] {
  const q = query.trim().toLowerCase();
  return files.filter(
    (f) =>
      (status === "all" || (status === "with_issues" ? f.issues.length > 0 : f.status === status)) &&
      (!q || f.filename.toLowerCase().includes(q)),
  );
}

export function countByStatus(files: JobFileResult[]): Record<FileStatus, number> {
  const c: Record<FileStatus, number> = { imported: 0, duplicate: 0, unsupported: 0, failed: 0 };
  for (const f of files) c[f.status] += 1;
  return c;
}

/** Percentage 0..100 for the progress bar; 100 when there is nothing to do. */
export function progressPct(done: number, total: number): number {
  if (total <= 0) return 100;
  return Math.min(100, Math.round((done / total) * 100));
}
