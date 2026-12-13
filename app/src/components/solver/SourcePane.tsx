import { Link } from "react-router-dom";
import type { SolveResponse } from "../../api";
import { CitationLink, OriginalLink } from "../ui";
import { pdfPageUrl } from "./helpers";
import { OriginBadge } from "./OriginBadge";

/** Left column below the input: the matched archive question and its original page. */
export function SourcePane({ r }: { r: SolveResponse }) {
  const m = r.match;
  const official = r.sections.F.official_answer?.option ?? null;
  return (
    <div className="space-y-4">
      {m ? (
        <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">
              {m.exam.label} · Spørgsmål {m.question_no}
              {m.problem_no !== null ? ` · Opgave ${m.problem_no}` : ""}
            </h2>
            <span
              className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${m.confidence === "exact" ? "bg-emerald-100 text-emerald-900" : "bg-amber-100 text-amber-900"}`}
            >
              {m.confidence === "exact" ? "Exact match" : "Likely match"}
            </span>
            <span className="text-xs uppercase text-slate-400">{m.language}</span>
            <Link to={`/question/${m.question_id}`} className="ml-auto text-sm text-sky-700 underline hover:text-sky-900">
              Open question
            </Link>
          </div>
          {m.options.length > 0 && (
            <ol className="space-y-1">
              {m.options.map((o) => (
                <li
                  key={o.option_no}
                  className={`flex items-center gap-2 rounded px-2 py-1 text-sm ${o.option_no === official ? "bg-emerald-50 font-semibold text-emerald-900 ring-1 ring-emerald-300" : ""}`}
                >
                  <span className="inline-block w-5 text-slate-500">{o.option_no}</span>
                  <span className="source-text flex-1">{o.text}</span>
                  {o.option_no === official && <OriginBadge origin="official_answer" />}
                </li>
              ))}
            </ol>
          )}
          <p className="mt-2 text-xs text-slate-500">
            Source: <CitationLink c={m.citation} />
          </p>
        </section>
      ) : (
        <p className="rounded border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
          Not found in the exam archive — method and calculation below are from templates only.
        </p>
      )}
      {r.source_page && (
        <section className="rounded-lg border border-slate-200 bg-white p-2 shadow-sm">
          <div className="mb-2 flex flex-wrap items-center gap-2 px-2 pt-1 text-xs text-slate-500">
            <span>
              {r.source_page.filename}, p. {r.source_page.page}
            </span>
            <span className="ml-auto">
              <OriginalLink docId={r.source_page.document_id} page={r.source_page.page} />
            </span>
          </div>
          <iframe
            title={`${r.source_page.filename} page ${r.source_page.page}`}
            src={pdfPageUrl(r.source_page.document_id, r.source_page.page)}
            className="h-[70vh] min-h-96 w-full rounded border border-slate-200"
          />
        </section>
      )}
    </div>
  );
}
