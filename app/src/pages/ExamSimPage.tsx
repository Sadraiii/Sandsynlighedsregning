import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { AnswerSources, CitationLink, ErrorNote, OriginalLink, Panel } from "../components/ui";
import {
  examSimApi,
  formatClock,
  formatDuration,
  keyAction,
  OUTCOME_LABEL,
  type Outcome,
  problemStart,
  type ResultQuestion,
  type Results,
  type Session,
  type SessionQuestion,
  timerTone,
  unansweredCount,
} from "../learning/examSimApi";
import { useAsync } from "../useAsync";

export default function ExamSimPage() {
  return (
    <Routes>
      <Route path="" element={<StartScreen />} />
      <Route path=":id" element={<RunningExam />} />
      <Route path=":id/results" element={<ResultsView />} />
    </Routes>
  );
}

function errText(e: unknown): string {
  return String(e instanceof Error ? e.message : e);
}

// ---------------------------------------------------------------- start screen + history

function StartScreen() {
  const navigate = useNavigate();
  const sources = useAsync(() => examSimApi.sources(), []);
  const history = useAsync(() => examSimApi.sessions(), []);
  const [source, setSource] = useState("mixed");
  const [language, setLanguage] = useState("da");
  const [minutes, setMinutes] = useState(240);
  const [seed, setSeed] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (sources.error) return <ErrorNote error={sources.error} />;
  const exams = sources.data?.exams ?? [];
  const mixedLangs = sources.data?.mixed.languages ?? [];

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const exam = exams.find((e) => `${e.source}|${e.language}` === source);
      const s = await examSimApi.start({
        source: exam ? exam.source : "mixed",
        language: exam ? exam.language : language,
        duration_minutes: minutes,
        seed: seed.trim() === "" ? null : Number(seed),
      });
      navigate(`/exam-sim/${s.id}`);
    } catch (e) {
      setError(errText(e));
      setBusy(false);
    }
  }

  const running = (history.data ?? []).filter((s) => s.status === "running");

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Exam simulator</h1>
      <p className="text-sm text-slate-600">
        Like the real 02405 exam: 30 multiple-choice questions, 4 hours, all aids allowed. Correct answer +5, wrong
        answer −1, "Ved ikke" (option 6) or unanswered 0. Answers are saved as you go, so you can close the app and
        resume.
      </p>
      {running.length > 0 && (
        <p className="rounded border border-sky-200 bg-sky-50 p-3 text-sm text-sky-900">
          You have {running.length === 1 ? "an exam" : `${running.length} exams`} in progress:{" "}
          {running.map((s) => (
            <Link key={s.id} to={`/exam-sim/${s.id}`} className="mr-2 underline">
              {s.label} ({formatClock(s.remaining_s)} left)
            </Link>
          ))}
        </p>
      )}
      <Panel title="New exam">
        <div className="grid gap-3 text-sm sm:grid-cols-2">
          <label className="flex flex-col gap-1">
            <span className="text-slate-600">Questions</span>
            <select className="rounded border px-2 py-1" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="mixed">Mixed: 30 questions across past papers</option>
              {exams.map((e) => (
                <option key={`${e.source}|${e.language}`} value={`${e.source}|${e.language}`}>
                  {e.label} ({e.language}, {e.questions} questions
                  {e.full_answer_key ? ", full answer key" : `, ${e.with_answer} with official answer`})
                </option>
              ))}
            </select>
          </label>
          {source === "mixed" && (
            <label className="flex flex-col gap-1">
              <span className="text-slate-600">Language</span>
              <select
                className="rounded border px-2 py-1"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
              >
                {(mixedLangs.length ? mixedLangs : [{ language: "da", questions: 0 }]).map((l) => (
                  <option key={l.language} value={l.language}>
                    {l.language} ({l.questions} questions)
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="flex flex-col gap-1">
            <span className="text-slate-600">Time (minutes)</span>
            <input
              type="number"
              min={1}
              max={720}
              className="rounded border px-2 py-1"
              value={minutes}
              onChange={(e) => setMinutes(Math.max(1, Math.min(720, Number(e.target.value) || 1)))}
            />
          </label>
          {source === "mixed" && (
            <label className="flex flex-col gap-1">
              <span className="text-slate-600">Seed (optional, repeats the same selection)</span>
              <input className="rounded border px-2 py-1" value={seed} onChange={(e) => setSeed(e.target.value)} />
            </label>
          )}
        </div>
        <div className="mt-3 flex items-center gap-3">
          <button
            type="button"
            disabled={busy || sources.loading}
            onClick={() => void start()}
            className="rounded bg-sky-700 px-4 py-1.5 text-sm font-semibold text-white hover:bg-sky-800 disabled:opacity-50"
          >
            {busy ? "Starting…" : "Start exam"}
          </button>
          {error && <span className="text-sm text-red-700">{error}</span>}
        </div>
      </Panel>
      <Panel title="History">
        {history.loading ? (
          <p className="text-sm text-slate-500">Loading…</p>
        ) : !history.data?.length ? (
          <p className="text-sm text-slate-500">No exams taken yet.</p>
        ) : (
          <table className="w-full text-sm">
            <thead className="text-left text-slate-500">
              <tr>
                <th className="py-1">Started</th>
                <th>Questions</th>
                <th>Answered</th>
                <th>Score</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {history.data.map((s) => (
                <tr key={s.id} className="border-t border-slate-100">
                  <td className="py-1">{new Date(s.started_at).toLocaleString()}</td>
                  <td>{s.label}</td>
                  <td>
                    {s.answered_count}/{s.question_count}
                  </td>
                  <td>{s.status === "finished" ? `${s.score ?? 0} / ${s.max_score ?? 0}` : "in progress"}</td>
                  <td className="text-right">
                    <Link
                      className="text-sky-700 underline"
                      to={s.status === "finished" ? `/exam-sim/${s.id}/results` : `/exam-sim/${s.id}`}
                    >
                      {s.status === "finished" ? "Results" : "Resume"}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}

// ---------------------------------------------------------------- running exam

const TONE_CLASS = {
  normal: "bg-slate-100 text-slate-800",
  warning: "bg-amber-100 text-amber-900 ring-1 ring-amber-300",
  danger: "bg-red-100 text-red-800 ring-1 ring-red-400",
} as const;

function RunningExam() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  // Local clock: the deadline expressed in this machine's time, resynced from server remaining_s.
  const deadlineRef = useRef<number>(0);
  const [remaining, setRemaining] = useState(0);
  const finishingRef = useRef(false);

  const resync = useCallback((remainingS: number) => {
    deadlineRef.current = Date.now() + remainingS * 1000;
    setRemaining(remainingS);
  }, []);

  useEffect(() => {
    let live = true;
    examSimApi.session(id).then(
      (s) => {
        if (!live) return;
        if (s.status === "finished") {
          navigate(`/exam-sim/${id}/results`, { replace: true });
          return;
        }
        setSession(s);
        resync(s.remaining_s);
        const firstOpen = s.questions.findIndex((q) => q.chosen_option === null);
        setIndex(firstOpen >= 0 ? firstOpen : 0);
      },
      (e: unknown) => live && setError(errText(e)),
    );
    return () => {
      live = false;
    };
  }, [id, navigate, resync]);

  const submit = useCallback(async () => {
    if (finishingRef.current) return;
    finishingRef.current = true;
    setSubmitting(true);
    try {
      await examSimApi.finish(id);
      navigate(`/exam-sim/${id}/results`);
    } catch (e) {
      finishingRef.current = false;
      setSubmitting(false);
      setSaveError(errText(e));
    }
  }, [id, navigate]);

  useEffect(() => {
    if (!session) return;
    const t = window.setInterval(() => {
      const left = Math.max(0, Math.round((deadlineRef.current - Date.now()) / 1000));
      setRemaining(left);
      if (left <= 0) void submit();
    }, 1000);
    return () => window.clearInterval(t);
  }, [session, submit]);

  const save = useCallback(
    async (position: number, chosen: number | null, flagged: boolean) => {
      setSession((s) =>
        s
          ? {
              ...s,
              questions: s.questions.map((q) =>
                q.position === position ? { ...q, chosen_option: chosen, flagged } : q,
              ),
            }
          : s,
      );
      try {
        const r = await examSimApi.answer(id, position, chosen, flagged);
        setSaveError(null);
        resync(r.remaining_s);
      } catch (e) {
        const msg = errText(e);
        if (msg.startsWith("409")) {
          navigate(`/exam-sim/${id}/results`);
          return;
        }
        setSaveError(`Answer to question ${position} was not saved: ${msg}`);
      }
    },
    [id, navigate, resync],
  );

  const questions = session?.questions ?? [];
  const current: SessionQuestion | undefined = questions[index];

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (!current || e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        if (!(target instanceof HTMLInputElement && target.type === "radio")) return;
      }
      const a = keyAction(e.key);
      if (!a) return;
      e.preventDefault();
      if (a.kind === "select") void save(current.position, a.option, current.flagged);
      else if (a.kind === "flag") void save(current.position, current.chosen_option, !current.flagged);
      else if (a.kind === "next") setIndex((i) => Math.min(questions.length - 1, i + 1));
      else setIndex((i) => Math.max(0, i - 1));
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, questions.length, save]);

  if (error) return <ErrorNote error={error} />;
  if (!session || !current) return <p className="text-sm text-slate-500">Loading…</p>;

  const q = current.question;
  const groupStart = problemStart(questions, index);
  const groupQ = questions[groupStart]?.question;
  const groupEnd = (() => {
    let j = groupStart;
    while (j + 1 < questions.length && problemStart(questions, j + 1) === groupStart) j += 1;
    return j;
  })();
  const unanswered = unansweredCount(questions);
  const flagged = questions.filter((x) => x.flagged).length;
  const tone = timerTone(remaining);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">{session.label}</h1>
        <span
          className={`rounded px-3 py-1 font-mono text-lg font-semibold ${TONE_CLASS[tone]}`}
          title="Time remaining (kept by the backend)"
          aria-live="polite"
        >
          {formatClock(remaining)}
        </span>
        <span className="text-sm text-slate-500">
          {questions.length - unanswered}/{questions.length} answered · {flagged} flagged
        </span>
        <button
          type="button"
          onClick={() => setConfirming(true)}
          className="ml-auto rounded bg-slate-800 px-3 py-1.5 text-sm font-semibold text-white hover:bg-slate-900"
        >
          Submit exam
        </button>
      </div>

      {confirming && (
        <div className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="mb-2">
            Submit now?{" "}
            {unanswered > 0
              ? `${unanswered} question${unanswered === 1 ? " is" : "s are"} unanswered and will count as "Ved ikke" (0 points).`
              : "All questions are answered."}
            {flagged > 0 ? ` ${flagged} flagged.` : ""} You cannot change answers afterwards.
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => void submit()}
              className="rounded bg-amber-700 px-3 py-1 font-semibold text-white hover:bg-amber-800 disabled:opacity-50"
            >
              {submitting ? "Submitting…" : "Yes, submit"}
            </button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded border px-3 py-1">
              Keep working
            </button>
          </div>
        </div>
      )}
      {saveError && <p className="rounded border border-red-200 bg-red-50 p-2 text-sm text-red-800">{saveError}</p>}

      <nav aria-label="Question navigator" className="grid grid-cols-10 gap-1 sm:grid-cols-15">
        {questions.map((x, i) => (
          <button
            key={x.position}
            type="button"
            onClick={() => setIndex(i)}
            title={`${x.chosen_option === null ? "Not answered" : x.chosen_option === 6 ? "Ved ikke" : `Answered ${x.chosen_option}`}${x.flagged ? ", flagged" : ""}`}
            className={`relative rounded py-1 text-xs font-medium ${
              i === index ? "ring-2 ring-sky-600" : ""
            } ${x.chosen_option === null ? "bg-white text-slate-600 border border-slate-300" : x.chosen_option === 6 ? "bg-slate-300 text-slate-800" : "bg-sky-600 text-white"}`}
          >
            {x.position}
            {x.flagged && <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-amber-500" />}
          </button>
        ))}
      </nav>

      {q === null ? (
        <p className="text-sm text-red-700">This question is no longer in the database.</p>
      ) : (
        <>
          {groupQ && groupQ.problem_text && (
            <Panel
              title={`${groupQ.problem_no !== null ? `Opgave ${groupQ.problem_no}` : "Problem"} · ${groupQ.exam.label}${
                groupEnd > groupStart ? ` · questions ${groupStart + 1}–${groupEnd + 1}` : ""
              }`}
            >
              <p className="source-text">{groupQ.problem_text}</p>
            </Panel>
          )}
          <Panel
            title={`Question ${current.position} of ${questions.length} · Spørgsmål ${q.question_no}`}
            right={<OriginalLink docId={q.citation.document_id} page={q.citation.page} />}
          >
            {!q.parse_ok && (
              <p className="mb-2 rounded border border-amber-200 bg-amber-50 p-2 text-sm text-amber-900">
                The text of this question could not be extracted cleanly. Check the original page.
              </p>
            )}
            <p className="source-text mb-3 font-medium">{q.stem_text}</p>
            <fieldset className="space-y-1">
              <legend className="sr-only">Options</legend>
              {[1, 2, 3, 4, 5, 6].map((n) => {
                const opt = q.options.find((o) => o.option_no === n);
                const text = opt?.text ?? (n === 6 ? "Ved ikke" : "(option not extracted, see original)");
                return (
                  <label
                    key={n}
                    className={`flex cursor-pointer items-start gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50 ${
                      current.chosen_option === n ? "bg-sky-50 ring-1 ring-sky-300" : ""
                    }`}
                  >
                    <input
                      type="radio"
                      name={`q-${current.position}`}
                      checked={current.chosen_option === n}
                      onChange={() => void save(current.position, n, current.flagged)}
                      className="mt-1"
                    />
                    <span className="w-5 text-slate-500">{n}</span>
                    <span className={n === 6 ? "italic text-slate-600" : "source-text"}>{text}</span>
                  </label>
                );
              })}
            </fieldset>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
              <button
                type="button"
                disabled={index === 0}
                onClick={() => setIndex(index - 1)}
                className="rounded border px-3 py-1 disabled:opacity-40"
              >
                ← Previous
              </button>
              <button
                type="button"
                disabled={index >= questions.length - 1}
                onClick={() => setIndex(index + 1)}
                className="rounded border px-3 py-1 disabled:opacity-40"
              >
                Next →
              </button>
              <button
                type="button"
                onClick={() => void save(current.position, current.chosen_option, !current.flagged)}
                className={`rounded border px-3 py-1 ${current.flagged ? "border-amber-400 bg-amber-100" : ""}`}
              >
                {current.flagged ? "Unflag" : "Flag for review"}
              </button>
              {current.chosen_option !== null && (
                <button
                  type="button"
                  onClick={() => void save(current.position, null, current.flagged)}
                  className="rounded px-3 py-1 text-slate-500 underline"
                >
                  Clear answer
                </button>
              )}
              <span className="ml-auto text-xs text-slate-500">Keys: 1–6 select · n/p next/previous · f flag</span>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- results

const OUTCOME_CLASS: Record<Outcome, string> = {
  correct: "bg-emerald-600 text-white",
  wrong: "bg-red-600 text-white",
  ved_ikke: "bg-slate-300 text-slate-800",
  unscored: "bg-amber-200 text-amber-900",
};

function ResultsView() {
  const id = Number(useParams().id);
  const { data: r, error, loading } = useAsync(() => examSimApi.results(id), [id]);
  if (error) {
    if (error.startsWith("409")) {
      return (
        <p className="text-sm">
          This exam is still running. <Link to={`/exam-sim/${id}`} className="text-sky-700 underline">Resume it</Link>.
        </p>
      );
    }
    return <ErrorNote error={error} />;
  }
  if (loading || !r) return <p className="text-sm text-slate-500">Loading…</p>;
  return <ResultsBody r={r} />;
}

function ResultsBody({ r }: { r: Results }) {
  const score = r.score ?? 0;
  const max = r.max_score ?? 150;
  const pct = max > 0 ? Math.max(0, Math.min(100, (score / max) * 100)) : 0;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">Results · {r.label}</h1>
        <Link to="/exam-sim" className="ml-auto text-sm text-sky-700 underline">
          New exam / history
        </Link>
      </div>
      <Panel title="Score">
        <p className="text-3xl font-semibold">
          {score} <span className="text-lg text-slate-500">/ {max}</span>
        </p>
        <div className="my-2 h-3 w-full overflow-hidden rounded bg-slate-200" role="img" aria-label={`${score} of ${max}`}>
          <div className="h-full bg-sky-600" style={{ width: `${pct}%` }} />
        </div>
        <ul className="flex flex-wrap gap-4 text-sm">
          {(Object.keys(OUTCOME_LABEL) as Outcome[]).map((o) => (
            <li key={o}>
              <span className={`mr-1 rounded px-1.5 py-0.5 text-xs font-semibold ${OUTCOME_CLASS[o]}`}>{r.counts[o]}</span>
              {OUTCOME_LABEL[o]}
            </li>
          ))}
        </ul>
        <p className="mt-2 text-sm text-slate-600">
          Time used: {formatDuration(r.time_used_s)} of {formatDuration(r.duration_s)}.
          {r.counts.unscored > 0 &&
            ` ${r.counts.unscored} question(s) have no agreed official answer and give 0 points (best possible here: ${r.scorable_max}).`}
        </p>
        {r.cohort.questions_with_stats > 0 && (
          <p className="mt-1 text-sm text-slate-600">
            On the {r.cohort.questions_with_stats} questions with published statistics you answered{" "}
            {r.cohort.your_pct_correct}% correctly; the students who sat those exams averaged{" "}
            {r.cohort.cohort_pct_correct}% correct.
          </p>
        )}
      </Panel>
      <Panel title="By topic">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-500">
            <tr>
              <th className="py-1">Topic</th>
              <th>Questions</th>
              <th>Correct</th>
              <th>Wrong</th>
              <th>Ved ikke</th>
              <th>Unscored</th>
              <th>Points</th>
            </tr>
          </thead>
          <tbody>
            {r.topics.map((t) => (
              <tr key={t.code} className="border-t border-slate-100">
                <td className="py-1">
                  {t.code !== "unknown" ? `${t.code} ` : ""}
                  {t.name_en}
                  {t.method === "guess" && <span className="ml-1 text-xs text-slate-400">(guessed topic)</span>}
                </td>
                <td>{t.questions}</td>
                <td>{t.correct}</td>
                <td>{t.wrong}</td>
                <td>{t.ved_ikke}</td>
                <td>{t.unscored}</td>
                <td>
                  {t.points} / {t.max_points}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      {r.questions.map((q) => (
        <ResultQuestionCard key={q.position} q={q} />
      ))}
    </div>
  );
}

function optionText(q: ResultQuestion, n: number | null): string {
  if (n === null) return "";
  const t = q.question.options.find((o) => o.option_no === n)?.text;
  return t ? ` (${t.length > 60 ? `${t.slice(0, 60)}…` : t})` : "";
}

function ResultQuestionCard({ q }: { q: ResultQuestion }) {
  const [open, setOpen] = useState(q.outcome !== "correct");
  const qq = q.question;
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded px-2 py-0.5 text-xs font-semibold ${OUTCOME_CLASS[q.outcome]}`}>
          {q.points > 0 ? `+${q.points}` : q.points}
        </span>
        <h2 className="font-semibold">
          {q.position}. {qq.exam.label} · Spørgsmål {qq.question_no}
          {qq.problem_no !== null ? ` · Opgave ${qq.problem_no}` : ""}
        </h2>
        {q.flagged && <span className="text-xs text-amber-700">flagged</span>}
        <Link to={`/question/${q.question_id}`} className="text-sm text-sky-700 underline">
          Open question
        </Link>
        <button type="button" onClick={() => setOpen(!open)} className="ml-auto text-sm text-slate-500 underline">
          {open ? "Hide details" : "Show details"}
        </button>
      </div>
      <p className="mt-1 text-sm">
        Your answer:{" "}
        <strong>
          {q.chosen_option === null ? "unanswered (Ved ikke)" : q.chosen_option === 6 ? "6 (Ved ikke)" : q.chosen_option}
        </strong>
        {q.chosen_option !== null && q.chosen_option !== 6 ? optionText(q, q.chosen_option) : ""} · Official answer:{" "}
        <strong>{q.correct_option ?? (q.official_answers.length ? "sources disagree" : "none imported")}</strong>
        {optionText(q, q.correct_option)}
        {q.pct_correct !== null ? ` · ${q.pct_correct}% of students answered correctly` : ""}
      </p>
      {open && (
        <div className="mt-3 space-y-3">
          {qq.problem_text && <p className="source-text text-sm text-slate-700">{qq.problem_text}</p>}
          <p className="source-text text-sm font-medium">{qq.stem_text}</p>
          <p className="text-xs text-slate-500">
            Source: <CitationLink c={qq.citation} />
          </p>
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Official answer sources (verbatim)
            </h3>
            {q.official_answers.length ? (
              <AnswerSources answers={q.official_answers} />
            ) : (
              <p className="text-sm text-slate-500">No official answer imported. The app does not invent one.</p>
            )}
          </div>
          {q.solution_pages.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Official worked solution</h3>
              {q.solution_pages.map((p) => (
                <div key={`${p.document_id}-${p.page}`} className="mt-1">
                  <p className="text-xs text-slate-500">
                    <CitationLink c={{ document_id: p.document_id, filename: p.filename, page: p.page }} />
                  </p>
                  <p className="source-text max-h-64 overflow-auto rounded bg-slate-50 p-2 text-sm">{p.text}</p>
                </div>
              ))}
            </div>
          )}
          {q.hints.length > 0 && (
            <div className="rounded border border-violet-200 bg-violet-50 p-3">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-violet-800">
                Method hints (generated by the app, not official)
              </h3>
              <ul className="mt-1 space-y-2 text-sm">
                {q.hints.map((h, i) => (
                  <li key={`${h.level}-${i}`}>
                    <span className="font-medium">{h.title}</span>
                    {h.generated ? (
                      <span className="ml-1 rounded bg-violet-200 px-1 text-xs text-violet-900">generated</span>
                    ) : (
                      <span className="ml-1 rounded bg-emerald-200 px-1 text-xs text-emerald-900">from course material</span>
                    )}
                    <p className="whitespace-pre-line text-slate-700">{h.text}</p>
                    {h.reference && <p className="text-xs text-slate-500">{h.reference}</p>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
