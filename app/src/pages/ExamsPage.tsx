import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ErrorNote, Panel } from "../components/ui";
import { useAsync } from "../useAsync";

function ExamQuestions({ examId }: { examId: number }) {
  const { data, error } = useAsync(() => api.examQuestions(examId), [examId]);
  if (error) return <ErrorNote error={error} />;
  return (
    <ul className="ml-4 mt-2 space-y-1 text-sm">
      {(data ?? []).map((q) => (
        <li key={q.id}>
          <Link to={`/question/${q.id}`} className="text-sky-700 hover:underline">
            {q.language.toUpperCase()} Spørgsmål {q.question_no}
          </Link>{" "}
          <span className="text-slate-600">{q.stem_text.slice(0, 120)}</span>
        </li>
      ))}
    </ul>
  );
}

export default function ExamsPage() {
  const { data, error, loading } = useAsync(() => api.exams(), []);
  const [open, setOpen] = useState<number | null>(null);
  if (error) return <ErrorNote error={error} />;
  return (
    <Panel title="Exam archive">
      {loading && <p className="text-sm text-slate-500">Loading…</p>}
      <ul className="divide-y divide-slate-100">
        {(data ?? []).map((e) => (
          <li key={e.id} className="py-2">
            <button onClick={() => setOpen(open === e.id ? null : e.id)} className="text-left font-medium hover:underline">
              {e.label}
            </button>{" "}
            <span className="text-sm text-slate-500">
              {e.questions} questions{e.languages ? ` (${e.languages})` : ""} · official answers for {e.answered}
            </span>
            {open === e.id && <ExamQuestions examId={e.id} />}
          </li>
        ))}
      </ul>
    </Panel>
  );
}
