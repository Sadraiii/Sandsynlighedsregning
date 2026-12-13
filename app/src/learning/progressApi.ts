// Client and pure helpers for weakness tracking (backend: api/progress.py, learning/stats.py).
import { API_BASE } from "../api";

export type TopicStatus = "not started" | "weak" | "improving" | "solid";

export interface FlashcardState {
  cards: number;
  reviewed: number;
  due: number;
  lapses: number;
}

export interface BucketStats {
  attempts: number;
  judged: number;
  correct: number;
  wrong: number;
  dont_know: number;
  unscored: number;
  points: number;
  accuracy: number | null;
  avg_points: number | null;
  hints_used: number;
  recent_accuracy: number | null;
  earlier_accuracy: number | null;
  trend: number | null;
  last_practised: string | null;
  mastery: number;
  confidence: number;
  status: TopicStatus;
  attempted_questions: number;
}

export interface TopicStats extends BucketStats {
  code: string;
  name: string;
  level: "chapter" | "section" | "unclassified";
  parent: string | null;
  archive_questions: number;
  exams_with_topic: number;
  exam_frequency: number;
  coverage: number | null;
  flashcards: FlashcardState;
}

export interface ChapterStats extends TopicStats {
  sections: TopicStats[];
}

export interface TopicsResponse {
  total_exams: number;
  chapters: ChapterStats[];
  unclassified: TopicStats;
}

export interface ExamSessionRow {
  id: number;
  source: string;
  language: string | null;
  started_at: string;
  finished_at: string;
  score: number | null;
  max_score: number | null;
  pct: number | null;
}

export interface ProgressSummary {
  has_activity: boolean;
  totals: BucketStats & {
    practice_attempts: number;
    exam_attempts: number;
    archive_questions: number;
    archive_exams: number;
  };
  status_counts: Record<TopicStatus, number>;
  exam_sessions: ExamSessionRow[];
  expected_exam_score: { score: number; max_score: number; basis: string } | null;
  flashcards: FlashcardState;
  practice_since_last_exam: number;
}

export interface Recommendation {
  topic_code: string | null;
  topic_name: string;
  status: TopicStatus | null;
  priority: number | null;
  action: "practice" | "flashcards" | "exam_sim";
  reason: string;
  link: string;
}

export interface MissedQuestion {
  question_id: number;
  exam_label: string;
  exam_date: string;
  question_no: number;
  stem: string;
  times_wrong: number;
  times_answered: number;
  last_wrong_at: string | null;
  topics: string[];
  link: string;
}

export interface ResetResult {
  attempts_deleted: number;
  flashcard_reviews_deleted: number;
  exam_sessions_deleted: number;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API_BASE + path, init);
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

export const progressApi = {
  summary: () => request<ProgressSummary>("/progress/summary"),
  topics: () => request<TopicsResponse>("/progress/topics"),
  recommendations: (limit = 5) => request<Recommendation[]>(`/progress/recommendations?limit=${limit}`),
  missed: (limit = 20) => request<MissedQuestion[]>(`/progress/missed?limit=${limit}`),
  reset: (includeExamSessions = false) =>
    request<ResetResult>(
      `/progress?confirm=true${includeExamSessions ? "&include_exam_sessions=true" : ""}`,
      { method: "DELETE" },
    ),
};

// ---- pure helpers -------------------------------------------------------------

export function pct(x: number | null | undefined, digits = 0): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  return `${(x * 100).toFixed(digits)}%`;
}

export function signedPoints(x: number | null | undefined): string {
  if (x === null || x === undefined) return "–";
  const r = Math.round(x * 100) / 100;
  return `${r > 0 ? "+" : ""}${r}`;
}

export function trendLabel(trend: number | null): string {
  if (trend === null) return "";
  const pts = Math.round(trend * 100);
  if (pts >= 5) return `▲ ${pts}`;
  if (pts <= -5) return `▼ ${-pts}`;
  return "→";
}

export const STATUS_STYLE: Record<TopicStatus, { badge: string; bar: string; label: string }> = {
  "not started": { badge: "bg-slate-100 text-slate-600", bar: "bg-slate-300", label: "Not started" },
  weak: { badge: "bg-red-100 text-red-800", bar: "bg-red-500", label: "Weak" },
  improving: { badge: "bg-amber-100 text-amber-900", bar: "bg-amber-500", label: "Improving" },
  solid: { badge: "bg-emerald-100 text-emerald-800", bar: "bg-emerald-600", label: "Solid" },
};

export const ACTION_LABEL: Record<Recommendation["action"], string> = {
  practice: "Practise",
  flashcards: "Review flashcards",
  exam_sim: "Start exam simulation",
};

/** Bar width for a 0..1 value, clamped, as a CSS percentage. */
export function barWidth(x: number | null | undefined): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "0%";
  return `${Math.max(0, Math.min(1, x)) * 100}%`;
}

export function shortDate(iso: string | null): string {
  if (!iso) return "–";
  return iso.slice(0, 10);
}
