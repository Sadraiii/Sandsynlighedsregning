import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, type Citation, type OfficialAnswer, PROVENANCE_LABEL } from "../api";

export function CitationLink({ c, label }: { c: Citation; label?: string }) {
  return (
    <Link
      to={`/library/${c.document_id}?page=${c.page}`}
      className="text-sky-700 underline decoration-dotted hover:text-sky-900"
      title="Open the indexed page text"
    >
      {label ?? `${c.filename}, p. ${c.page}`}
    </Link>
  );
}

export function OriginalLink({ docId, page }: { docId: number; page?: number }) {
  const href = api.fileUrl(docId) + (page ? `#page=${page}` : "");
  return (
    <a href={href} target="_blank" rel="noreferrer" className="text-sky-700 underline hover:text-sky-900">
      Open original{page ? ` at p. ${page}` : ""}
    </a>
  );
}

/** Agreed official answer, or null when sources are missing or disagree. */
export function agreedAnswer(answers: OfficialAnswer[]): number | null {
  const options = new Set(answers.map((a) => a.option));
  return options.size === 1 ? [...options][0]! : null;
}

export function AnswerBadge({ answers }: { answers: OfficialAnswer[] }) {
  if (answers.length === 0) {
    return <span className="rounded bg-slate-200 px-2 py-0.5 text-xs text-slate-700">No official answer imported</span>;
  }
  const agreed = agreedAnswer(answers);
  if (agreed === null) {
    return <span className="rounded bg-amber-200 px-2 py-0.5 text-xs text-amber-900">Official sources disagree</span>;
  }
  const pct = answers.find((a) => a.pct_correct !== null)?.pct_correct;
  return (
    <span className="rounded bg-emerald-600 px-2 py-0.5 text-xs font-semibold text-white">
      Official answer: {agreed}
      {pct != null ? ` · ${pct}% of students correct` : ""}
    </span>
  );
}

export function AnswerSources({ answers }: { answers: OfficialAnswer[] }) {
  return (
    <ul className="space-y-1 text-sm">
      {answers.map((a) => (
        <li key={`${a.citation.document_id}-${a.option}`}>
          <span className="font-medium">{PROVENANCE_LABEL[a.provenance]}</span>: option {a.option} —{" "}
          <CitationLink c={a.citation} />
        </li>
      ))}
    </ul>
  );
}

export function Panel({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex items-center justify-between gap-4">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  );
}

export function ErrorNote({ error }: { error: string }) {
  return (
    <p className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">
      {error}. Is the local backend running? Start it with <code>python -m dtu02405 serve</code>.
    </p>
  );
}
