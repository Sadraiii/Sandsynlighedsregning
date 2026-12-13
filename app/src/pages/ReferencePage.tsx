import { type KeyboardEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { type DistributionEntry, type ReferenceEntry, referenceApi } from "../api";
import { MathText, Tex } from "../components/Tex";
import { ErrorNote, Panel } from "../components/ui";
import { filterEntries, type KindFilter } from "../referenceSearch";
import { useAsync } from "../useAsync";

// The whole reference is small (~50 entries): load once per app session and filter in memory.
let cache: Promise<ReferenceEntry[]> | null = null;
function loadAll(): Promise<ReferenceEntry[]> {
  if (!cache) {
    cache = referenceApi.referenceAll().catch((e: unknown) => {
      cache = null;
      throw e;
    });
  }
  return cache;
}

const KIND_CHIPS: { value: KindFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "distribution", label: "Distributions" },
  { value: "formula", label: "Formulas" },
];

const FAMILY_LABEL: Record<string, string> = { discrete: "Discrete", continuous: "Continuous", joint: "Joint" };

function hasWarning(e: ReferenceEntry): boolean {
  return (e.other_conventions ?? []).some((c) => c.severity === "warning");
}

export default function ReferencePage() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const all = useAsync(loadAll, []);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<KindFilter>("all");
  const [cursor, setCursor] = useState(0);
  const view = params.get("view") === "table" ? "table" : "detail";
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const results = useMemo(() => filterEntries(all.data ?? [], query, kind), [all.data, query, kind]);
  const selected = slug ? (all.data ?? []).find((e) => e.slug === slug) : results[0];

  // "/" or Ctrl/Cmd+K focuses the search box from anywhere on the page.
  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA");
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => setCursor(0), [query, kind]);

  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-index="${cursor}"]`)?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  function open(e: ReferenceEntry) {
    navigate({ pathname: `/reference/${e.slug}`, search: params.toString() });
  }

  function onSearchKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setCursor((c) => Math.min(c + 1, Math.max(results.length - 1, 0)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setCursor((c) => Math.max(c - 1, 0));
    } else if (e.key === "Enter") {
      const hit = results[cursor];
      if (hit) open(hit);
    } else if (e.key === "Escape") {
      setQuery("");
    }
  }

  function setView(v: "detail" | "table") {
    const next = new URLSearchParams(params);
    if (v === "table") next.set("view", "table");
    else next.delete("view");
    setParams(next);
  }

  if (all.error) return <ErrorNote error={all.error} />;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <input
          ref={inputRef}
          autoFocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onSearchKey}
          placeholder="Search formulas and distributions (press / or Ctrl+K) — e.g. expo, bayes, varians"
          className="min-w-64 flex-1 rounded border border-slate-300 px-3 py-2 text-sm focus:border-sky-600 focus:outline-none"
          aria-label="Search the formula reference"
        />
        {KIND_CHIPS.map((c) => (
          <button
            key={c.value}
            type="button"
            onClick={() => setKind(c.value)}
            className={`rounded-full px-3 py-1 text-xs ${kind === c.value ? "bg-sky-700 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}
          >
            {c.label}
          </button>
        ))}
        <button
          type="button"
          onClick={() => setView(view === "table" ? "detail" : "table")}
          className="rounded border border-slate-300 px-3 py-1 text-xs text-slate-700 hover:bg-slate-100"
        >
          {view === "table" ? "Entry view" : "Distribution table"}
        </button>
      </div>

      {all.loading && !all.data ? <p className="text-sm text-slate-500">Loading reference…</p> : null}

      {view === "table" ? (
        <DistributionTable
          entries={results.filter((e): e is DistributionEntry => e.kind === "distribution")}
        />
      ) : (
        <div className="grid gap-3 md:grid-cols-[16rem_1fr]">
          <ul ref={listRef} className="max-h-[75vh] overflow-y-auto rounded-lg border border-slate-200 bg-white text-sm">
            {results.map((e, i) => (
              <li key={e.slug} data-index={i}>
                <button
                  type="button"
                  onClick={() => {
                    setCursor(i);
                    open(e);
                  }}
                  className={`flex w-full items-center gap-2 px-3 py-1.5 text-left ${
                    i === cursor ? "bg-sky-100" : selected?.slug === e.slug ? "bg-slate-100" : "hover:bg-slate-50"
                  }`}
                >
                  <span className="flex-1">
                    <span className="block">{e.name_en}</span>
                    <span className="block text-xs text-slate-500">
                      {e.kind === "distribution" ? FAMILY_LABEL[e.family] ?? e.family : e.family}
                      {e.name_da ? ` · ${e.name_da}` : ""}
                    </span>
                  </span>
                  {hasWarning(e) ? (
                    <span title="Other course material uses a different convention" className="text-amber-600">
                      ⚠
                    </span>
                  ) : null}
                </button>
              </li>
            ))}
            {all.data && results.length === 0 ? <li className="px-3 py-2 text-slate-500">No matches.</li> : null}
          </ul>
          <div>{selected ? <EntryDetail key={selected.slug} entry={selected} /> : null}</div>
        </div>
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</h3>
      {children}
    </div>
  );
}

function Bullets({ items }: { items: string[] }) {
  if (items.length === 0) return <p className="text-sm text-slate-500">—</p>;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm">
      {items.map((t, i) => (
        <li key={i}>
          <MathText text={t} />
        </li>
      ))}
    </ul>
  );
}

function EntryDetail({ entry }: { entry: ReferenceEntry }) {
  const detail = useAsync(() => referenceApi.referenceEntry(entry.slug), [entry.slug]);
  const related = detail.data?.related_entries;
  const conventions = entry.other_conventions ?? [];
  return (
    <Panel
      title={entry.kind === "distribution" ? "Distribution" : `Formula · ${entry.family}`}
      right={
        <span className="text-xs text-slate-600">
          {entry.pitman.map((p) => `Pitman §${p.section}`).join(", ")}
        </span>
      }
    >
      <div className="space-y-4">
        <div>
          <h2 className="text-xl font-semibold">
            {entry.name_en}{" "}
            {entry.kind === "distribution" ? <Tex latex={entry.notation} /> : null}
          </h2>
          {entry.name_da || entry.aliases?.length ? (
            <p className="text-sm text-slate-500">
              {[entry.name_da, ...(entry.aliases ?? [])].filter(Boolean).join(" · ")}
            </p>
          ) : null}
        </div>

        {conventions.map((c, i) => (
          <div
            key={i}
            className={`rounded border p-3 text-sm ${
              c.severity === "warning" ? "border-amber-300 bg-amber-50 text-amber-900" : "border-sky-200 bg-sky-50 text-sky-900"
            }`}
          >
            <p className="font-semibold">
              {c.severity === "warning" ? "⚠ " : ""}
              {c.source} differs from Pitman
            </p>
            <p>
              <MathText text={c.text} />
            </p>
          </div>
        ))}

        {entry.kind === "distribution" ? (
          <>
            <Section title="Parameters">
              <ul className="space-y-1 text-sm">
                {entry.parameters.map((p) => (
                  <li key={p.symbol}>
                    <Tex latex={p.symbol} />: <MathText text={p.name} /> (<Tex latex={p.constraint} />)
                  </li>
                ))}
              </ul>
            </Section>
            <Section title="Support">
              <Tex latex={entry.support} />
            </Section>
            {entry.formulas.map((f) => (
              <Section key={f.label} title={f.label}>
                <Tex latex={f.latex} display />
              </Section>
            ))}
            <div className="grid gap-3 sm:grid-cols-2">
              <Section title="Mean">
                <Tex latex={entry.mean} display />
              </Section>
              <Section title="Variance">
                <Tex latex={entry.variance} display />
              </Section>
              {entry.sd ? (
                <Section title="Standard deviation">
                  <Tex latex={entry.sd} display />
                </Section>
              ) : null}
            </div>
          </>
        ) : (
          <>
            <Tex latex={entry.latex} display />
            {(entry.extra_latex ?? []).map((f) => (
              <Section key={f.label} title={f.label}>
                <Tex latex={f.latex} display />
              </Section>
            ))}
            <Section title="Variables">
              <ul className="space-y-1 text-sm">
                {entry.variables.map((v) => (
                  <li key={v.symbol}>
                    <Tex latex={v.symbol} />: <MathText text={v.meaning} />
                  </li>
                ))}
              </ul>
            </Section>
          </>
        )}

        <Section title="Conditions">
          <Bullets items={entry.conditions} />
        </Section>
        <Section title="Typical uses">
          <Bullets items={entry.uses} />
        </Section>
        <Section title="Worked example">
          <div className="space-y-2 rounded bg-slate-50 p-3 text-sm">
            <p>
              <MathText text={entry.example.problem} />
            </p>
            <ol className="list-decimal space-y-1 pl-5">
              {entry.example.steps.map((s, i) => (
                <li key={i}>
                  <MathText text={s} />
                </li>
              ))}
            </ol>
            <p className="font-semibold">
              Answer: <MathText text={entry.example.answer} />
            </p>
          </div>
        </Section>
        <Section title="Common mistakes">
          <Bullets items={entry.mistakes} />
        </Section>
        <Section title="Related">
          {related ? (
            <div className="flex flex-wrap gap-2 text-sm">
              {related.map((r) => (
                <Link key={r.slug} to={`/reference/${r.slug}`} className="text-sky-700 underline hover:text-sky-900">
                  {r.name_en}
                </Link>
              ))}
              {related.length === 0 ? <span className="text-slate-500">—</span> : null}
            </div>
          ) : (
            <div className="flex flex-wrap gap-2 text-sm">
              {entry.related.map((s) => (
                <Link key={s} to={`/reference/${s}`} className="text-sky-700 underline hover:text-sky-900">
                  {s}
                </Link>
              ))}
            </div>
          )}
        </Section>
        <Section title="Pitman">
          <ul className="space-y-1 text-sm">
            {entry.pitman.map((p, i) => (
              <li key={i}>
                Pitman §{p.section}
                {p.note ? (
                  <>
                    {" "}
                    — <MathText text={p.note} />
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </Section>
      </div>
    </Panel>
  );
}

function DistributionTable({ entries }: { entries: DistributionEntry[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-3 py-2">Distribution</th>
            <th className="px-3 py-2">Support</th>
            <th className="px-3 py-2">PMF / PDF</th>
            <th className="px-3 py-2">Mean</th>
            <th className="px-3 py-2">Variance</th>
            <th className="px-3 py-2">Pitman</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e.slug} className="border-t border-slate-100 align-top">
              <td className="px-3 py-2">
                <Link to={`/reference/${e.slug}`} className="text-sky-700 underline hover:text-sky-900">
                  {e.name_en}
                </Link>{" "}
                {hasWarning(e) ? <span className="text-amber-600" title="Other course material differs">⚠</span> : null}
                <div>
                  <Tex latex={e.notation} />
                </div>
              </td>
              <td className="px-3 py-2">
                <Tex latex={e.support} />
              </td>
              <td className="px-3 py-2">{e.formulas[0] ? <Tex latex={e.formulas[0].latex} /> : null}</td>
              <td className="px-3 py-2">
                <Tex latex={e.mean} />
              </td>
              <td className="px-3 py-2">
                <Tex latex={e.variance} />
              </td>
              <td className="px-3 py-2 text-xs">{e.pitman.map((p) => `§${p.section}`).join(", ")}</td>
            </tr>
          ))}
          {entries.length === 0 ? (
            <tr>
              <td colSpan={6} className="px-3 py-2 text-slate-500">
                No distributions match.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
