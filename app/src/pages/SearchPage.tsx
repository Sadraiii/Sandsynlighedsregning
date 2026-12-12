import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type SearchFilters } from "../api";
import { AnswerBadge, CitationLink, ErrorNote, Panel } from "../components/ui";
import { useAsync } from "../useAsync";

const KIND_OPTIONS: { value: string; label: string }[] = [
  { value: "exam", label: "Exam papers" },
  { value: "exam_solution", label: "Exam solutions" },
  { value: "answer_key", label: "Answer keys" },
  { value: "exercise_solution", label: "Exercise solutions" },
  { value: "slides", label: "Lecture slides" },
  { value: "newsletter", label: "Weekly newsletters" },
];

function readFilters(p: URLSearchParams): SearchFilters {
  return {
    kinds: p.getAll("kinds"),
    language: p.get("language") ?? "",
    yearFrom: p.get("year_from") ?? "",
    yearTo: p.get("year_to") ?? "",
  };
}

export default function SearchPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const filters = readFilters(params);
  const [draft, setDraft] = useState(q);
  const [draftFilters, setDraftFilters] = useState<SearchFilters>(filters);
  const result = useAsync(() => (q ? api.search(q, filters) : Promise.resolve(null)), [params.toString()]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const next = new URLSearchParams({ q: draft.trim() });
    draftFilters.kinds.forEach((k) => next.append("kinds", k));
    if (draftFilters.language) next.set("language", draftFilters.language);
    if (draftFilters.yearFrom) next.set("year_from", draftFilters.yearFrom);
    if (draftFilters.yearTo) next.set("year_to", draftFilters.yearTo);
    if (draft.trim()) setParams(next);
  }

  function toggleKind(kind: string) {
    setDraftFilters((f) => ({
      ...f,
      kinds: f.kinds.includes(kind) ? f.kinds.filter((k) => k !== kind) : [...f.kinds, kind],
    }));
  }

  const data = result.data;
  return (
    <div className="space-y-4">
      <form onSubmit={submit} className="space-y-3">
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(e);
          }}
          rows={4}
          placeholder="Paste an exam question or type keywords, e.g. 'hukommelsesløs eksponentialfordeling'"
          className="w-full rounded-lg border border-slate-300 p-3 text-sm focus:border-sky-500 focus:outline-none"
          autoFocus
        />
        <div className="flex flex-wrap items-center gap-3 text-sm">
          {KIND_OPTIONS.map((k) => (
            <label key={k.value} className="flex items-center gap-1">
              <input type="checkbox" checked={draftFilters.kinds.includes(k.value)} onChange={() => toggleKind(k.value)} />
              {k.label}
            </label>
          ))}
          <select
            value={draftFilters.language}
            onChange={(e) => setDraftFilters({ ...draftFilters, language: e.target.value })}
            className="rounded border border-slate-300 px-2 py-1"
          >
            <option value="">Any language</option>
            <option value="da">Danish</option>
            <option value="en">English</option>
          </select>
          <input
            type="number"
            placeholder="From year"
            value={draftFilters.yearFrom}
            onChange={(e) => setDraftFilters({ ...draftFilters, yearFrom: e.target.value })}
            className="w-28 rounded border border-slate-300 px-2 py-1"
          />
          <input
            type="number"
            placeholder="To year"
            value={draftFilters.yearTo}
            onChange={(e) => setDraftFilters({ ...draftFilters, yearTo: e.target.value })}
            className="w-28 rounded border border-slate-300 px-2 py-1"
          />
          <button type="submit" className="ml-auto rounded bg-sky-700 px-4 py-1.5 font-medium text-white hover:bg-sky-800">
            Search (Ctrl+Enter)
          </button>
        </div>
      </form>

      {result.error && <ErrorNote error={result.error} />}
      {result.loading && q && <p className="text-sm text-slate-500">Searching…</p>}

      {data && (
        <>
          <Panel title={`Matching exam questions (${data.questions.length})`}>
            {data.questions.length === 0 && <p className="text-sm text-slate-500">No exam question matched.</p>}
            <ul className="divide-y divide-slate-100">
              {data.questions.map((h) => (
                <li key={h.question_id} className="py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link to={`/question/${h.question_id}`} className="font-semibold text-slate-900 hover:underline">
                      {h.exam.label} · Spørgsmål {h.question_no}
                      {h.problem_no !== null && h.problem_no !== h.question_no ? ` (Opgave ${h.problem_no})` : ""}
                    </Link>
                    <span className="text-xs uppercase text-slate-400">{h.language}</span>
                    <AnswerBadge answers={h.official_answers} />
                    {!h.parse_ok && (
                      <span className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">Check against original</span>
                    )}
                  </div>
                  <p className="mt-1 text-sm text-slate-700">{h.snippet}</p>
                  <p className="mt-1 text-xs text-slate-500">
                    Source: <CitationLink c={h.citation} />
                  </p>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title={`Matching pages in all documents (${data.pages.length})`}>
            <ul className="divide-y divide-slate-100">
              {data.pages.map((p) => (
                <li key={`${p.document_id}-${p.page}`} className="py-2 text-sm">
                  <CitationLink
                    c={{ document_id: p.document_id, filename: p.filename, page: p.page }}
                    label={`${p.identifier ?? p.filename}, p. ${p.page}`}
                  />{" "}
                  <span className="text-xs text-slate-400">
                    {p.category} · {p.filename}
                  </span>
                  <p className="text-slate-700">{p.snippet}</p>
                </li>
              ))}
            </ul>
          </Panel>
        </>
      )}
    </div>
  );
}
