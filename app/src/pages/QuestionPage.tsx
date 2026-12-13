import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { AnswerBadge, AnswerSources, CitationLink, ErrorNote, OriginalLink, Panel, agreedAnswer } from "../components/ui";
import { useAsync } from "../useAsync";

export default function QuestionPage() {
  const id = Number(useParams().id);
  const { data: q, error, loading } = useAsync(() => api.question(id), [id]);
  if (error) return <ErrorNote error={error} />;
  if (loading || !q) return <p className="text-sm text-slate-500">Loading…</p>;
  const correct = agreedAnswer(q.official_answers);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">
          {q.exam.label} · Spørgsmål {q.question_no}
          {q.problem_no !== null ? ` · Opgave ${q.problem_no}` : ""}
        </h1>
        <AnswerBadge answers={q.official_answers} />
        <Link
          to={`/solve?question=${q.id}`}
          className="ml-auto rounded border border-sky-700 px-3 py-1 text-sm font-medium text-sky-800 hover:bg-sky-50"
        >
          Solve step by step
        </Link>
      </div>
      {!q.parse_ok && (
        <p className="rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          The text of this question could not be extracted cleanly (formulas or layout). Check the original page.
        </p>
      )}
      <Panel
        title="Question (verbatim from the exam paper)"
        right={<OriginalLink docId={q.citation.document_id} page={q.citation.page} />}
      >
        {q.problem_text && <p className="source-text mb-3">{q.problem_text}</p>}
        <p className="source-text mb-3 font-medium">{q.stem_text}</p>
        <ol className="space-y-1">
          {q.options.map((o) => (
            <li
              key={o.option_no}
              className={`rounded px-2 py-1 text-sm ${o.option_no === correct ? "bg-emerald-50 font-semibold text-emerald-900 ring-1 ring-emerald-300" : ""}`}
            >
              <span className="mr-2 inline-block w-5 text-slate-500">{o.option_no}</span>
              <span className="source-text">{o.text}</span>
            </li>
          ))}
        </ol>
        <p className="mt-3 text-xs text-slate-500">
          Source: <CitationLink c={q.citation} />
          {q.citation.page_end && q.citation.page_end !== q.citation.page ? `–${q.citation.page_end}` : ""}
        </p>
      </Panel>
      <Panel title="Official answer sources">
        {q.official_answers.length ? (
          <AnswerSources answers={q.official_answers} />
        ) : (
          <p className="text-sm text-slate-500">
            No official answer has been imported for this question. The app does not invent one.
          </p>
        )}
      </Panel>
      {q.solution_pages.length > 0 && (
        <Panel title="Official worked solution (how to get there)">
          {q.solution_pages.map((p) => (
            <div key={`${p.document_id}-${p.page}`} className="mb-4">
              <p className="mb-1 text-xs text-slate-500">
                <CitationLink c={{ document_id: p.document_id, filename: p.filename, page: p.page }} /> ·{" "}
                <OriginalLink docId={p.document_id} page={p.page} />
              </p>
              <p className="source-text rounded bg-slate-50 p-3">{p.text}</p>
            </div>
          ))}
        </Panel>
      )}
    </div>
  );
}
