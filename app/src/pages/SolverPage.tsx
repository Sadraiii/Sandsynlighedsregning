import { type FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type SolveRequest } from "../api";
import {
  loadDraft,
  loadRequest,
  questionToText,
  saveDraft,
  saveRequest,
} from "../components/solver/helpers";
import { OriginLegend } from "../components/solver/OriginBadge";
import { SolverSections } from "../components/solver/Sections";
import { SourcePane } from "../components/solver/SourcePane";
import { ErrorNote } from "../components/ui";
import { useAsync } from "../useAsync";

export default function SolverPage() {
  const [params, setParams] = useSearchParams();
  const questionParam = params.get("question");
  const [draft, setDraft] = useState<string>(() => loadDraft());
  const [request, setRequest] = useState<SolveRequest | null>(() => loadRequest());
  const [templateId, setTemplateId] = useState<string>(() => loadRequest()?.template_id ?? "");
  // Archive question the draft was loaded from; its id is sent only while the text is unchanged.
  const [linked, setLinked] = useState<{ id: number; text: string } | null>(() => {
    const r = loadRequest();
    return r && r.question_id !== null ? { id: r.question_id, text: r.text } : null;
  });
  const [loadError, setLoadError] = useState<string | null>(null);

  const templates = useAsync(() => api.solverTemplates(), []);
  const result = useAsync(() => (request ? api.solve(request) : Promise.resolve(null)), [JSON.stringify(request)]);

  useEffect(() => saveDraft(draft), [draft]);
  useEffect(() => saveRequest(request), [request]);

  // Opened from a question page: /solve?question=<id>
  useEffect(() => {
    const id = Number(questionParam);
    if (!questionParam || !Number.isInteger(id)) return;
    let live = true;
    setLoadError(null);
    api.question(id).then(
      (q) => {
        if (!live) return;
        const text = questionToText(q);
        setDraft(text);
        setLinked({ id, text });
        setTemplateId("");
        setRequest({ text, question_id: id, template_id: null });
        setParams({}, { replace: true });
      },
      (e: unknown) => live && setLoadError(String(e instanceof Error ? e.message : e)),
    );
    return () => {
      live = false;
    };
  }, [questionParam, setParams]);

  function solve(tid: string) {
    const text = draft.trim();
    if (!text) return;
    setRequest({
      text,
      question_id: linked && linked.text.trim() === text ? linked.id : null,
      template_id: tid || null,
    });
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    solve(templateId);
  }

  function chooseTemplate(tid: string) {
    setTemplateId(tid);
    if (request) solve(tid);
  }

  const busy = request !== null && result.loading;
  const r = result.data;
  const recognised = r && !request?.template_id ? r.template : null;

  return (
    <div className="grid gap-4 lg:h-full lg:grid-cols-2">
      <div className="space-y-4 lg:min-h-0 lg:overflow-y-auto lg:pr-2">
        <form onSubmit={submit} className="space-y-3">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(e);
            }}
            rows={8}
            placeholder="Paste an exam question (Danish or English), including the answer options"
            className="w-full rounded-lg border border-slate-300 p-3 text-sm focus:border-sky-500 focus:outline-none"
            autoFocus
          />
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex min-w-0 items-center gap-2">
              <span className="text-slate-600">Problem type</span>
              <select
                value={templateId}
                onChange={(e) => chooseTemplate(e.target.value)}
                disabled={!templates.data}
                className="min-w-0 max-w-xs rounded border border-slate-300 px-2 py-1"
              >
                <option value="">Recognised automatically</option>
                {(templates.data ?? []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.topic_code} {t.name_en}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              disabled={!draft.trim() || busy}
              className="ml-auto rounded bg-sky-700 px-4 py-1.5 font-medium text-white hover:bg-sky-800 disabled:cursor-not-allowed disabled:bg-slate-400"
            >
              {busy ? "Solving…" : "Solve (Ctrl+Enter)"}
            </button>
          </div>
          {recognised && (
            <p className="text-xs text-slate-500">
              Recognised as: {recognised.name_en} (topic {recognised.topic_code})
            </p>
          )}
          {templates.error && <p className="text-xs text-amber-800">Problem types could not be loaded: {templates.error}</p>}
        </form>
        {loadError && <ErrorNote error={loadError} />}
        {r && <SourcePane r={r} />}
      </div>

      <div className="space-y-4 lg:min-h-0 lg:overflow-y-auto lg:pr-2">
        <OriginLegend />
        {result.error && <ErrorNote error={result.error} />}
        {r && r.warnings.length > 0 && (
          <ul className="space-y-1 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            {r.warnings.map((w, i) => (
              <li key={i}>⚠ {w}</li>
            ))}
          </ul>
        )}
        {busy && <p className="text-sm text-slate-500">Solving…</p>}
        {!request && (
          <p className="text-sm text-slate-500">
            Paste a question and press Solve: the identification, givens, method, formulas, steps, result and similar exam
            questions appear here, each labelled with where it comes from.
          </p>
        )}
        {r && !busy && <SolverSections r={r} />}
      </div>
    </div>
  );
}
