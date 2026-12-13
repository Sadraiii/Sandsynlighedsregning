import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { SolveResponse, SolverItem, SolverValue } from "../../api";
import { AnswerSources, CitationLink, OriginalLink } from "../ui";
import { approx } from "./helpers";
import { OriginBadge } from "./OriginBadge";
import { Refs } from "./Refs";
import { Tex } from "./Tex";

function Section({ letter, title, children }: { letter: string; title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="mb-3 flex items-baseline gap-2 text-sm font-semibold uppercase tracking-wide text-slate-500">
        <span className="flex h-6 w-6 items-center justify-center rounded bg-slate-800 text-xs text-white">{letter}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-slate-500">{children}</p>;
}

function ItemList({ items, empty }: { items: SolverItem[]; empty: string }) {
  if (items.length === 0) return <Empty>{empty}</Empty>;
  return (
    <ul className="space-y-2">
      {items.map((it, i) => (
        <li key={i} className="flex items-start gap-2 text-sm">
          <OriginBadge origin={it.origin} />
          <div className="min-w-0 space-y-0.5">
            <p>{it.text}</p>
            {it.latex && <Tex latex={it.latex} display />}
            <Refs refs={it.refs} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function ValueTex({ v }: { v: SolverValue }) {
  const a = approx(v.float);
  return (
    <span className="inline-flex items-baseline gap-2">
      <Tex latex={v.latex || v.text} />
      {a !== null && a !== v.text && <span className="text-xs text-slate-500">≈ {a}</span>}
    </span>
  );
}

const AGREEMENT: Record<SolveResponse["sections"]["F"]["agreement"], { label: string; className: string }> = {
  agrees: { label: "Agrees with the official answer", className: "bg-emerald-50 text-emerald-900 ring-emerald-300" },
  disagrees: { label: "Disagrees with the official answer", className: "bg-amber-50 text-amber-900 ring-amber-300" },
  no_official: { label: "No official answer imported to compare with", className: "bg-slate-50 text-slate-700 ring-slate-300" },
  not_computed: { label: "No result computed", className: "bg-slate-50 text-slate-700 ring-slate-300" },
};

export function SolverSections({ r }: { r: SolveResponse }) {
  const { A, B, C, D, E, F, G } = r.sections;
  const agreement = AGREEMENT[F.agreement];
  return (
    <div className="space-y-4">
      <Section letter="A" title="Identification">
        {r.template ? (
          <p className="mb-2 text-sm">
            <span className="font-semibold">{r.template.name_en}</span>{" "}
            <span className="text-slate-500">
              ({r.template.name_da}) · topic {r.template.topic_code}
            </span>{" "}
            <Refs refs={r.template.refs} />
          </p>
        ) : (
          <p className="mb-2 text-sm text-slate-600">The problem type was not recognised. Pick one on the left to use its method.</p>
        )}
        <ItemList items={A.items} empty="No recognition cues." />
      </Section>

      <Section letter="B" title="Givens and what is asked">
        {B.givens.length === 0 ? (
          <Empty>No numbers could be read from the text.</Empty>
        ) : (
          <ul className="space-y-2">
            {B.givens.map((g, i) => (
              <li key={i} className="flex items-start gap-2 text-sm">
                <OriginBadge origin={g.origin} />
                <div className="min-w-0">
                  <p>
                    <Tex latex={g.symbol} /> = {g.value ? <ValueTex v={g.value} /> : <span className="text-slate-500">not read</span>}
                    <span className="text-slate-600"> — {g.meaning}</span>
                  </p>
                  {g.quote && (
                    <blockquote className="mt-1 border-l-2 border-slate-300 pl-2 text-xs text-slate-600">
                      from the text: “<mark className="bg-yellow-100 px-0.5">{g.quote}</mark>”
                    </blockquote>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-3 rounded bg-slate-50 p-2 text-sm">
          <span className="font-medium">Asked: </span>
          {B.asked ? <Tex latex={B.asked} /> : <span className="text-slate-500">not identified</span>}
          {B.asked_meaning && <span className="text-slate-600"> — {B.asked_meaning}</span>}
        </div>
        {!B.complete && (
          <p className="mt-2 text-sm text-amber-800">Not every value could be assigned unambiguously, so no result is computed.</p>
        )}
        {B.notes.length > 0 && (
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
            {B.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        )}
      </Section>

      <Section letter="C" title="Method choice">
        <ItemList items={C.items} empty="No method available for this text." />
      </Section>

      <Section letter="D" title="Formulas">
        {D.formulas.length === 0 ? (
          <Empty>No formulas.</Empty>
        ) : (
          <ul className="space-y-3">
            {D.formulas.map((f, i) => (
              <li key={i} className="text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <OriginBadge origin={f.refs.length ? "course_source" : "method_template"} />
                  <span className="font-medium">{f.name}</span>
                  <Refs refs={f.refs} />
                </div>
                <Tex latex={f.latex} display />
                {f.condition && <p className="text-xs text-slate-500">{f.condition}</p>}
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section letter="E" title="Steps">
        {E.official.map((o) => (
          <div key={`${o.document_id}-${o.page}`} className="mb-4">
            <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <OriginBadge origin={o.origin} />
              <CitationLink c={{ document_id: o.document_id, filename: o.filename, page: o.page }} />
              <OriginalLink docId={o.document_id} page={o.page} />
            </div>
            <p className="source-text max-h-96 overflow-y-auto rounded bg-slate-50 p-3">{o.text}</p>
          </div>
        ))}
        {E.steps.length === 0 ? (
          <Empty>
            {E.official.length ? "No derivation steps computed (see B)." : "No steps: the result could not be derived (see B)."}
          </Empty>
        ) : (
          <>
            {E.official.length > 0 && <h3 className="mb-2 text-xs font-semibold uppercase text-slate-500">Derivation</h3>}
            <ol className="space-y-3">
              {E.steps.map((s, i) => (
                <li key={i} className="flex items-start gap-2 text-sm">
                  <span className="mt-0.5 w-5 shrink-0 text-right text-slate-400">{i + 1}.</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <OriginBadge origin={s.origin} />
                      <span>{s.description}</span>
                    </div>
                    <Tex latex={s.latex} display />
                    {s.substituted && <Tex latex={s.substituted} display />}
                  </div>
                </li>
              ))}
            </ol>
          </>
        )}
      </Section>

      <Section letter="F" title="Result and traps">
        <div className="space-y-2 text-sm">
          {F.result ? (
            <div className="flex flex-wrap items-center gap-3">
              <OriginBadge origin={F.result.origin} />
              <span className="text-lg">
                <ValueTex v={F.result.value} />
              </span>
              <span className="text-slate-600">
                {F.result.matched_option !== null
                  ? `matches option ${F.result.matched_option}`
                  : "matches none of the options"}
              </span>
            </div>
          ) : (
            <Empty>No result computed.</Empty>
          )}
          {F.official_answer && (
            <div className="flex flex-wrap items-start gap-2">
              <OriginBadge origin="official_answer" />
              <div>
                <p className="font-medium">Official answer: option {F.official_answer.option}</p>
                <AnswerSources answers={F.official_answer.sources} />
              </div>
            </div>
          )}
          <div className={`rounded p-2 ring-1 ring-inset ${agreement.className}`}>
            <p className="font-medium">{agreement.label}</p>
            {F.agreement === "disagrees" && <p>The official answer stands; check the assumptions in B.</p>}
            {F.agreement === "not_computed" && B.notes.length > 0 && (
              <ul className="mt-1 list-disc pl-5">
                {B.notes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
        <h3 className="mb-2 mt-4 text-xs font-semibold uppercase text-slate-500">Traps</h3>
        <ItemList items={F.traps} empty="No known traps for this type." />
      </Section>

      <Section letter="G" title="Similar exam questions">
        {G.similar.length === 0 ? (
          <Empty>No similar questions found in the archive.</Empty>
        ) : (
          <ul className="divide-y divide-slate-100">
            {G.similar.map((s) => (
              <li key={s.question_id} className="py-2 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Link to={`/question/${s.question_id}`} className="font-semibold text-slate-900 hover:underline">
                    {s.exam.label} · Spørgsmål {s.question_no}
                  </Link>
                  {s.same_type && <span className="rounded bg-sky-100 px-1.5 py-0.5 text-[11px] text-sky-900">same type</span>}
                  {s.official_answer !== null ? (
                    <span className="rounded bg-emerald-600 px-1.5 py-0.5 text-[11px] font-semibold text-white">
                      Official answer: {s.official_answer}
                    </span>
                  ) : (
                    <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[11px] text-slate-700">No official answer</span>
                  )}
                </div>
                <p className="mt-0.5 text-slate-700">{s.snippet}</p>
                <p className="mt-0.5 text-xs text-slate-500">
                  {s.reason}
                  {s.solution && (
                    <>
                      {" · Official solution: "}
                      <CitationLink c={s.solution} /> · <OriginalLink docId={s.solution.document_id} page={s.solution.page} />
                    </>
                  )}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}
