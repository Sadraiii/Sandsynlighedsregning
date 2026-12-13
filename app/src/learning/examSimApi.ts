// Exam simulator client and pure helpers. Talks only to the local backend.
import { API_BASE, type Citation, type OfficialAnswer } from "../api";

export interface SimTopic {
  code: string;
  name_en: string;
  method: string;
  confidence: number | null;
}

export interface SimQuestion {
  id: number;
  exam: { id: number; label: string; date: string };
  question_no: number;
  problem_no: number | null;
  language: string;
  problem_text: string;
  stem_text: string;
  options: { option_no: number; text: string }[];
  parse_ok: boolean;
  citation: Citation;
  difficulty: string;
  pct_correct: number | null;
  topics: SimTopic[];
  has_answer: boolean;
  correct_option?: number | null;
  official_answers?: OfficialAnswer[];
}

export interface SessionSummary {
  id: number;
  source: string;
  label: string;
  language: string | null;
  duration_s: number;
  started_at: string;
  deadline: string;
  finished_at: string | null;
  status: "running" | "finished";
  remaining_s: number;
  server_time: string;
  score: number | null;
  max_score: number | null;
  question_count: number;
  answered_count: number;
  flagged_count: number;
}

export interface SessionQuestion {
  position: number;
  question_id: number;
  chosen_option: number | null;
  flagged: boolean;
  answered_at: string | null;
  question: SimQuestion | null;
}

export interface Session extends SessionSummary {
  questions: SessionQuestion[];
}

export interface AnswerSaved extends SessionSummary {
  saved: { position: number; chosen_option: number | null; flagged: boolean };
}

export interface Hint {
  level: number;
  kind: string;
  title: string;
  text: string;
  reference: string | null;
  generated: boolean;
}

export type Outcome = "correct" | "wrong" | "ved_ikke" | "unscored";

export interface ResultQuestion {
  position: number;
  question_id: number;
  question: SimQuestion;
  chosen_option: number | null;
  effective_option: number;
  correct_option: number | null;
  outcome: Outcome;
  points: number;
  flagged: boolean;
  pct_correct: number | null;
  official_answers: (OfficialAnswer & { official: true })[];
  solution_pages: { document_id: number; filename: string; page: number; text: string; official: true }[];
  hints: Hint[];
}

export interface TopicResult {
  code: string;
  name_en: string;
  method: string | null;
  questions: number;
  correct: number;
  wrong: number;
  ved_ikke: number;
  unscored: number;
  points: number;
  max_points: number;
}

export interface Results extends SessionSummary {
  scorable_max: number;
  counts: Record<Outcome, number>;
  time_used_s: number;
  topics: TopicResult[];
  cohort: {
    questions_with_stats: number;
    your_pct_correct: number | null;
    cohort_pct_correct: number | null;
    note: string;
  };
  questions: ResultQuestion[];
}

export interface ExamSource {
  source: string;
  exam_id: number;
  label: string;
  date: string;
  language: string;
  questions: number;
  with_answer: number;
  full_answer_key: boolean;
  unparsed: number;
}

export interface Sources {
  exams: ExamSource[];
  mixed: { source: "mixed"; label: string; languages: { language: string; questions: number }[] };
}

export interface StartParams {
  source: string;
  language: string | null;
  duration_minutes: number;
  seed?: number | null;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API_BASE + path, {
    ...init,
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep status text
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return (await res.json()) as T;
}

export const examSimApi = {
  sources: () => call<Sources>("/exam-sim/sources"),
  sessions: () => call<SessionSummary[]>("/exam-sim/sessions"),
  start: (p: StartParams) => call<Session>("/exam-sim/sessions", { method: "POST", body: JSON.stringify(p) }),
  session: (id: number) => call<Session>(`/exam-sim/sessions/${id}`),
  answer: (id: number, position: number, chosen_option: number | null, flagged: boolean) =>
    call<AnswerSaved>(`/exam-sim/sessions/${id}/answers/${position}`, {
      method: "PUT",
      body: JSON.stringify({ chosen_option, flagged }),
    }),
  finish: (id: number) => call<Results>(`/exam-sim/sessions/${id}/finish`, { method: "POST" }),
  results: (id: number) => call<Results>(`/exam-sim/sessions/${id}/results`),
};

// ---------------------------------------------------------------- pure helpers

/** Seconds as h:mm:ss (or m:ss under an hour). Negative values show as 0:00. */
export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}

/** Human duration, e.g. "3 h 12 min" or "45 min". */
export function formatDuration(totalSeconds: number): string {
  const min = Math.round(Math.max(0, totalSeconds) / 60);
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

export type TimerTone = "normal" | "warning" | "danger";

/** Warning colours at 30 and 10 minutes left. */
export function timerTone(remainingSeconds: number): TimerTone {
  if (remainingSeconds <= 10 * 60) return "danger";
  if (remainingSeconds <= 30 * 60) return "warning";
  return "normal";
}

/** True when this question starts a new problem group, so its shared text should be shown. */
export function startsProblem(questions: SessionQuestion[], index: number): boolean {
  const cur = questions[index]?.question;
  if (!cur) return false;
  const prev = questions[index - 1]?.question;
  if (!prev) return true;
  if (cur.problem_no === null) return true;
  return prev.exam.id !== cur.exam.id || prev.problem_no !== cur.problem_no;
}

/** Index of the first question of the problem that question `index` belongs to. */
export function problemStart(questions: SessionQuestion[], index: number): number {
  let i = index;
  while (i > 0 && !startsProblem(questions, i)) i -= 1;
  return i;
}

export function unansweredCount(questions: SessionQuestion[]): number {
  return questions.filter((q) => q.chosen_option === null).length;
}

/** Map a keyboard key to an action in the running exam, or null. */
export type KeyAction = { kind: "select"; option: number } | { kind: "next" } | { kind: "prev" } | { kind: "flag" };

export function keyAction(key: string): KeyAction | null {
  if (/^[1-6]$/.test(key)) return { kind: "select", option: Number(key) };
  const k = key.toLowerCase();
  if (k === "n" || key === "ArrowRight") return { kind: "next" };
  if (k === "p" || key === "ArrowLeft") return { kind: "prev" };
  if (k === "f") return { kind: "flag" };
  return null;
}

export const OUTCOME_LABEL: Record<Outcome, string> = {
  correct: "Correct",
  wrong: "Wrong",
  ved_ikke: "Ved ikke / unanswered",
  unscored: "Unscored (no agreed official answer)",
};
