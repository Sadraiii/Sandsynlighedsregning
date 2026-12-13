// Practice mode client: archived exam questions with progressive hints.
import { API_BASE, type Citation, type ExamRef, type OfficialAnswer } from "../api";

export type Difficulty = "easy" | "medium" | "hard" | "unknown";
export type AnswerStatus = "correct" | "wrong" | "dont_know" | "unscored";

export interface Topic {
  code: string;
  name_en: string;
  method: string;
  confidence: number | null;
}

export interface PracticeFilters {
  chapter: string;
  section: string;
  difficulty: string;
  examId: string;
  language: string;
  onlyWrong: boolean;
  onlyUnanswered: boolean;
}

export const EMPTY_FILTERS: PracticeFilters = {
  chapter: "",
  section: "",
  difficulty: "",
  examId: "",
  language: "",
  onlyWrong: false,
  onlyUnanswered: false,
};

export interface PracticeSummary {
  id: number;
  exam: ExamRef;
  question_no: number;
  problem_no: number | null;
  language: string;
  stem_preview: string;
  parse_ok: boolean;
  difficulty: Difficulty;
  has_answer: boolean;
  topics: Topic[];
  attempts: number;
  last_result: AnswerStatus | null;
}

export interface PracticeList {
  total: number;
  limit: number;
  offset: number;
  items: PracticeSummary[];
}

export interface PracticeQuestion {
  id: number;
  exam: ExamRef;
  question_no: number;
  problem_no: number | null;
  language: string;
  problem_text: string;
  stem_text: string;
  options: { option_no: number; text: string }[];
  parse_ok: boolean;
  citation: Citation;
  difficulty: Difficulty;
  pct_correct: number | null;
  topics: Topic[];
  has_answer: boolean;
  correct_option?: number | null;
  official_answers?: OfficialAnswer[];
}

export interface NextResponse {
  question: PracticeQuestion | null;
  matching: number;
  max_hint_level: number;
}

export interface Hint {
  level: number;
  kind: string;
  title: string;
  text: string;
  reference: string | null;
  generated: boolean;
  citation: Citation | null;
}

export interface HintsResponse {
  question_id: number;
  level: number;
  max_level: number;
  hints: Hint[];
}

export interface Attempt {
  id: number;
  question_id: number;
  chosen_option: number;
  correct_option: number | null;
  is_correct: boolean | null;
  score: number;
  hints_used: number;
  time_ms: number | null;
  answered_at: string;
}

export interface AnswerResponse {
  attempt: Attempt;
  status: AnswerStatus;
  note: string;
  question: PracticeQuestion;
  hints: Hint[];
  solution_pages: { document_id: number; filename: string; page: number; text: string }[];
}

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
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

/** Query string for the practice filters (empty values are left out). */
export function filterQuery(f: PracticeFilters, extra: Record<string, string | number | number[]> = {}): string {
  const p = new URLSearchParams();
  if (f.section) p.set("section", f.section);
  else if (f.chapter) p.set("chapter", f.chapter);
  if (f.difficulty) p.set("difficulty", f.difficulty);
  if (f.examId) p.set("exam_id", f.examId);
  if (f.language) p.set("language", f.language);
  if (f.onlyWrong) p.set("only_wrong", "true");
  if (f.onlyUnanswered) p.set("only_unanswered", "true");
  for (const [k, v] of Object.entries(extra)) {
    if (Array.isArray(v)) v.forEach((x) => p.append(k, String(x)));
    else p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** Filters from deep-link params: `?topic=4` (chapter) or `?topic=4.2` (section), `&difficulty=hard`. */
export function filtersFromParams(params: URLSearchParams): PracticeFilters {
  const topic = params.get("topic") ?? "";
  const section = params.get("section") ?? (topic.includes(".") ? topic : "");
  const chapter = params.get("chapter") ?? (section ? (section.split(".")[0] ?? "") : topic);
  const difficulty = params.get("difficulty") ?? "";
  return {
    ...EMPTY_FILTERS,
    chapter,
    section,
    difficulty: ["easy", "medium", "hard", "unknown"].includes(difficulty) ? difficulty : "",
    examId: params.get("exam_id") ?? "",
    language: params.get("language") ?? "",
    onlyWrong: params.get("only_wrong") === "true",
    onlyUnanswered: params.get("only_unanswered") === "true",
  };
}

/** Deep-link params for the current filters (inverse of filtersFromParams). */
export function filtersToParams(f: PracticeFilters): URLSearchParams {
  const p = new URLSearchParams();
  const topic = f.section || f.chapter;
  if (topic) p.set("topic", topic);
  if (f.difficulty) p.set("difficulty", f.difficulty);
  if (f.examId) p.set("exam_id", f.examId);
  if (f.language) p.set("language", f.language);
  if (f.onlyWrong) p.set("only_wrong", "true");
  if (f.onlyUnanswered) p.set("only_unanswered", "true");
  return p;
}

export const SCORE_LABEL: Record<AnswerStatus, string> = {
  correct: "+5",
  wrong: "−1",
  dont_know: "0",
  unscored: "unscored",
};

export interface TopicRow {
  id: number;
  parent_id: number | null;
  level: string;
  code: string;
  name_en: string;
  name_da: string | null;
}

export const practiceApi = {
  topics: () => getJson<TopicRow[]>("/topics"),
  list: (f: PracticeFilters, limit = 50, offset = 0) =>
    getJson<PracticeList>(`/practice/questions${filterQuery(f, { limit, offset })}`),
  next: (f: PracticeFilters, exclude: number[] = []) =>
    getJson<NextResponse>(`/practice/next${filterQuery(f, { exclude })}`),
  hints: (id: number, level: number) => getJson<HintsResponse>(`/practice/questions/${id}/hints?level=${level}`),
  answer: (body: { question_id: number; chosen_option: number; hints_used: number; time_ms: number | null }) =>
    getJson<AnswerResponse>("/practice/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
};
