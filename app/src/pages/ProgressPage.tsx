import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNote, Panel } from "../components/ui";
import {
  ACTION_LABEL,
  STATUS_STYLE,
  barWidth,
  pct,
  progressApi,
  shortDate,
  signedPoints,
  trendLabel,
  type ChapterStats,
  type MissedQuestion,
  type ProgressSummary,
  type Recommendation,
  type TopicStats,
  type TopicsResponse,
} from "../learning/progressApi";
import { useAsync } from "../useAsync";

interface ProgressData {
  summary: ProgressSummary;
  topics: TopicsResponse;
  recs: Recommendation[];
  missed: MissedQuestion[];
}

async function loadAll(): Promise<ProgressData> {
  const [summary, topics, recs, missed] = await Promise.all([
    progressApi.summary(),
    progressApi.topics(),
    progressApi.recommendations(5),
    progressApi.missed(15),
  ]);
  return { summary, topics, recs, missed };
}

export default function ProgressPage() {
  const [reload, setReload] = useState(0);
  const { data, error, loading } = useAsync(loadAll, [reload]);
  if (error) return <ErrorNote error={error} />;
  if (loading || !data) return <p className="text-sm text-slate-500">Loading…</p>;
  const { summary, topics, recs, missed } = data;

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Progress and weak spots</h1>
      {!summary.has_activity && (
        <p className="rounded border border-sky-200 bg-sky-50 p-3 text-sm text-sky-900">
          Answer some practice questions to see your weak spots.{" "}
          <Link to="/practice" className="font-medium underline">
            Start practising
          </Link>
        </p>
      )}
      <Tiles s={summary} />
      <Panel title="What to do next">
        <RecommendationList recs={recs} />
      </Panel>
      <Panel title="Topics (Pitman chapters 1–6)">
        <TopicTable t={topics} />
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Exam simulator history">
          <ExamHistory s={summary} />
        </Panel>
        <Panel title="Most-missed questions">
          <MissedList missed={missed} />
        </Panel>
      </div>
      <ResetBox onDone={() => setReload((n) => n + 1)} />
    </div>
  );
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

function Tiles({ s }: { s: ProgressSummary }) {
  const t = s.totals;
  const exp = s.expected_exam_score;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
      <Tile
        label="Answered"
        value={String(t.attempts)}
        sub={`${t.practice_attempts} practice · ${t.exam_attempts} exam`}
      />
      <Tile
        label="Accuracy"
        value={pct(t.accuracy)}
        sub={`${t.correct} right · ${t.wrong} wrong · ${t.dont_know} ved ikke`}
      />
      <Tile label="Points" value={signedPoints(t.points)} sub={`${signedPoints(t.avg_points)} per question`} />
      <Tile
        label="Expected exam score"
        value={exp ? `${exp.score} / ${exp.max_score}` : "–"}
        sub={exp ? "estimate, see below" : "needs 15+ answered questions"}
      />
      <Tile
        label="Sections"
        value={`${s.status_counts.solid} solid`}
        sub={`${s.status_counts.weak} weak · ${s.status_counts.improving} improving · ${s.status_counts["not started"]} not started`}
      />
      {exp && <p className="col-span-full text-xs text-slate-500">{exp.basis}</p>}
    </div>
  );
}

function RecommendationList({ recs }: { recs: Recommendation[] }) {
  if (recs.length === 0) {
    return (
      <p className="text-sm text-slate-500">
        No recommendations yet. Once questions are tagged with topics and you have practised, the weakest
        frequently-examined topics appear here.
      </p>
    );
  }
  return (
    <ol className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {recs.map((r, i) => (
        <li key={`${r.action}-${r.topic_code ?? "exam"}-${i}`} className="flex flex-col rounded border border-slate-200 p-3">
          <div className="mb-1 flex items-center gap-2">
            <span className="text-xs text-slate-400">#{i + 1}</span>
            <span className="font-medium">
              {r.topic_code ? `${r.topic_code} ` : ""}
              {r.topic_name}
            </span>
            {r.status && (
              <span className={`ml-auto rounded px-1.5 py-0.5 text-xs ${STATUS_STYLE[r.status].badge}`}>
                {STATUS_STYLE[r.status].label}
              </span>
            )}
          </div>
          <p className="mb-3 flex-1 text-sm text-slate-600">{r.reason}</p>
          <Link
            to={r.link}
            className="self-start rounded bg-sky-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-800"
          >
            {ACTION_LABEL[r.action]}
          </Link>
        </li>
      ))}
    </ol>
  );
}

function AccuracyBar({ t }: { t: TopicStats }) {
  const style = STATUS_STYLE[t.status];
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-28 overflow-hidden rounded bg-slate-100" title={`Mastery estimate ${pct(t.mastery)}`}>
        <div className={`h-full ${style.bar}`} style={{ width: t.judged ? barWidth(t.accuracy) : "0%" }} />
      </div>
      <span className="w-10 text-right text-xs tabular-nums">{t.judged ? pct(t.accuracy) : "–"}</span>
    </div>
  );
}

function TopicRow({
  t,
  totalExams,
  open,
  onToggle,
}: {
  t: TopicStats;
  totalExams: number;
  open?: boolean;
  onToggle?: () => void;
}) {
  const isChapter = t.level === "chapter";
  const style = STATUS_STYLE[t.status];
  const practiceLink = `/practice?topic=${t.code}`;
  return (
    <tr className={isChapter ? "border-t border-slate-200 bg-slate-50 font-medium" : "text-slate-700"}>
      <td className="py-1.5 pr-2">
        {isChapter ? (
          <button type="button" onClick={onToggle} className="text-left hover:text-sky-800" aria-expanded={open}>
            <span className="mr-1 inline-block w-3 text-slate-400">{open ? "▾" : "▸"}</span>
            {t.code}. {t.name}
          </button>
        ) : (
          <span className="pl-5">
            {t.code} {t.name}
          </span>
        )}
      </td>
      <td className="px-2">
        <span className={`rounded px-1.5 py-0.5 text-xs ${style.badge}`}>{style.label}</span>
      </td>
      <td className="px-2">
        <AccuracyBar t={t} />
      </td>
      <td className="px-2 text-right tabular-nums">{t.judged}</td>
      <td className="px-2 text-right tabular-nums">{signedPoints(t.avg_points)}</td>
      <td className="px-2 text-right text-xs tabular-nums">{trendLabel(t.trend)}</td>
      <td className="px-2 text-right text-xs tabular-nums" title="Archive questions attempted / tagged">
        {t.attempted_questions}/{t.archive_questions}
      </td>
      <td className="px-2 text-right text-xs tabular-nums" title="Exams containing this topic">
        {t.exams_with_topic}/{totalExams}
      </td>
      <td className="px-2 text-right text-xs tabular-nums" title="Flashcards due / total">
        {t.flashcards.cards ? `${t.flashcards.due}/${t.flashcards.cards}` : "–"}
      </td>
      <td className="px-2 text-xs">{shortDate(t.last_practised)}</td>
      <td className="pl-2 text-right">
        {t.archive_questions > 0 && (
          <Link to={practiceLink} className="text-xs text-sky-700 underline hover:text-sky-900">
            Practise
          </Link>
        )}
      </td>
    </tr>
  );
}

function TopicTable({ t }: { t: TopicsResponse }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const toggle = (code: string) => setOpen((o) => ({ ...o, [code]: !o[code] }));
  const u = t.unclassified;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-slate-500">
            <th className="py-1 pr-2">Topic</th>
            <th className="px-2">Status</th>
            <th className="px-2">Accuracy</th>
            <th className="px-2 text-right">Answered</th>
            <th className="px-2 text-right">Pts/q</th>
            <th className="px-2 text-right">Trend</th>
            <th className="px-2 text-right">Covered</th>
            <th className="px-2 text-right">Exams</th>
            <th className="px-2 text-right">Cards due</th>
            <th className="px-2">Last</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {t.chapters.map((ch: ChapterStats) => (
            <ChapterRows
              key={ch.code}
              ch={ch}
              totalExams={t.total_exams}
              open={!!open[ch.code]}
              onToggle={() => toggle(ch.code)}
            />
          ))}
          {(u.attempts > 0 || u.archive_questions > 0) && (
            <tr className="border-t border-slate-200 text-slate-500">
              <td className="py-1.5 pr-2 italic">Unclassified questions</td>
              <td className="px-2">
                <span className={`rounded px-1.5 py-0.5 text-xs ${STATUS_STYLE[u.status].badge}`}>
                  {STATUS_STYLE[u.status].label}
                </span>
              </td>
              <td className="px-2">
                <AccuracyBar t={u} />
              </td>
              <td className="px-2 text-right tabular-nums">{u.judged}</td>
              <td className="px-2 text-right tabular-nums">{signedPoints(u.avg_points)}</td>
              <td className="px-2 text-right text-xs">{trendLabel(u.trend)}</td>
              <td className="px-2 text-right text-xs tabular-nums">
                {u.attempted_questions}/{u.archive_questions}
              </td>
              <td colSpan={4} />
            </tr>
          )}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">
        Accuracy counts “ved ikke” as not correct; questions without an agreed official answer are not scored.
        Status uses a mastery estimate that weights recent answers more and stays cautious with few answers.
      </p>
    </div>
  );
}

function ChapterRows({
  ch,
  totalExams,
  open,
  onToggle,
}: {
  ch: ChapterStats;
  totalExams: number;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <TopicRow t={ch} totalExams={totalExams} open={open} onToggle={onToggle} />
      {open && ch.sections.map((s) => <TopicRow key={s.code} t={s} totalExams={totalExams} />)}
    </>
  );
}

function ExamHistory({ s }: { s: ProgressSummary }) {
  if (s.exam_sessions.length === 0) {
    return (
      <p className="text-sm text-slate-500">
        No finished exam simulations yet.{" "}
        <Link to="/exam-sim" className="text-sky-700 underline">
          Take one
        </Link>
      </p>
    );
  }
  return (
    <ul className="space-y-2 text-sm">
      {s.exam_sessions.map((e) => (
        <li key={e.id} className="flex items-center gap-3">
          <span className="w-24 text-xs text-slate-500">{shortDate(e.finished_at)}</span>
          <div className="h-2 flex-1 overflow-hidden rounded bg-slate-100">
            <div className="h-full bg-sky-600" style={{ width: barWidth(e.pct) }} />
          </div>
          <span className="w-20 text-right tabular-nums">
            {e.score ?? "–"} / {e.max_score ?? "–"}
          </span>
          <span className="w-24 truncate text-xs text-slate-500" title={e.source}>
            {e.source === "mixed" ? "mixed" : e.source.replace(/^exam:/, "exam #")}
          </span>
        </li>
      ))}
    </ul>
  );
}

function MissedList({ missed }: { missed: MissedQuestion[] }) {
  if (missed.length === 0) {
    return <p className="text-sm text-slate-500">No open mistakes. Questions you get wrong stay here until you get them right.</p>;
  }
  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {missed.map((m) => (
        <li key={m.question_id} className="py-1.5">
          <Link to={m.link} className="font-medium text-sky-700 hover:text-sky-900">
            {m.exam_label} · Spørgsmål {m.question_no}
          </Link>
          <span className="ml-2 text-xs text-red-700">
            wrong {m.times_wrong}× of {m.times_answered}
          </span>
          {m.topics.length > 0 && <span className="ml-2 text-xs text-slate-500">{m.topics.join(", ")}</span>}
          <p className="source-text truncate text-xs text-slate-500">{m.stem}</p>
        </li>
      ))}
    </ul>
  );
}

function ResetBox({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState<"idle" | "confirm" | "busy">("idle");
  const [alsoExams, setAlsoExams] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  async function doReset() {
    setStep("busy");
    try {
      const r = await progressApi.reset(alsoExams);
      setMsg(
        `Deleted ${r.attempts_deleted} answers, ${r.flashcard_reviews_deleted} flashcard review states` +
          (alsoExams ? ` and ${r.exam_sessions_deleted} exam simulations` : "") +
          ".",
      );
      setStep("idle");
      onDone();
    } catch (e: unknown) {
      setMsg(`Reset failed: ${e instanceof Error ? e.message : String(e)}`);
      setStep("idle");
    }
  }

  return (
    <Panel title="Reset progress">
      {step === "idle" && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => {
              setMsg(null);
              setStep("confirm");
            }}
            className="rounded border border-red-300 px-3 py-1.5 text-sm text-red-700 hover:bg-red-50"
          >
            Reset all progress…
          </button>
          {msg && <p className="text-sm text-slate-600">{msg}</p>}
        </div>
      )}
      {step !== "idle" && (
        <div className="space-y-2 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-900">
          <p>
            This deletes every answered question (practice and exam) and all flashcard review state on this computer.
            It cannot be undone.
          </p>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={alsoExams} onChange={(e) => setAlsoExams(e.target.checked)} />
            Also delete exam simulator history
          </label>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={step === "busy"}
              onClick={() => void doReset()}
              className="rounded bg-red-700 px-3 py-1.5 font-medium text-white hover:bg-red-800 disabled:opacity-50"
            >
              {step === "busy" ? "Deleting…" : "Yes, delete everything"}
            </button>
            <button
              type="button"
              disabled={step === "busy"}
              onClick={() => setStep("idle")}
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </Panel>
  );
}
