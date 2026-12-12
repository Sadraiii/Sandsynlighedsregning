// Typed client for the local backend (FastAPI on 127.0.0.1). No other network access.

export const API_BASE: string = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8765";

export interface Citation {
  document_id: number;
  filename: string;
  page: number;
  page_end?: number;
}

export interface OfficialAnswer {
  option: number;
  pct_correct: number | null;
  provenance: "official_answer_key" | "official_exam_solution";
  excerpt: string;
  citation: Citation;
}

export interface ExamRef {
  id: number;
  date: string;
  label: string;
}

export interface QuestionHit {
  type: "question";
  question_id: number;
  exam: ExamRef;
  question_no: number;
  problem_no: number | null;
  language: string;
  snippet: string;
  citation: Citation;
  parse_ok: boolean;
  official_answers: OfficialAnswer[];
  score: number;
}

export interface PageHit {
  type: "page";
  document_id: number;
  filename: string;
  identifier: string | null;
  kind: string;
  category: string;
  source_priority: number;
  page: number;
  snippet: string;
  score: number;
}

export interface SearchResponse {
  terms: string[];
  questions: QuestionHit[];
  pages: PageHit[];
}

export interface QuestionDetail {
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
  official_answers: OfficialAnswer[];
  solution_pages: { document_id: number; filename: string; page: number; text: string }[];
}

export interface DocumentRow {
  id: number;
  original_filename: string;
  category: string;
  kind: string;
  language: string | null;
  academic_year: number | null;
  exam_date: string | null;
  identifier: string | null;
  pitman_ref: string | null;
  week: number | null;
  source_priority: number;
  is_official: number;
  page_count: number;
  text_status: "full" | "partial" | "none";
  imported_at: string;
}

export interface PageText {
  document_id: number;
  filename: string;
  page_no: number;
  page_count: number;
  text: string;
  text_method: string;
}

export interface ExamRow {
  id: number;
  exam_date: string;
  label: string;
  sitting: string;
  questions: number;
  answered: number;
  languages: string | null;
}

export interface ExamQuestionRow {
  id: number;
  question_no: number;
  problem_no: number | null;
  language: string;
  stem_text: string;
  page_start: number;
  parse_ok: number;
}

export interface ImportIssue {
  id: number;
  document_id: number | null;
  filename: string;
  severity: "error" | "review" | "info";
  message: string;
  created_at: string;
}

export interface ImportResult {
  imported: number;
  duplicates: number;
  unsupported: number;
  failed: number;
  questions: number;
  answers: number;
  disagreements: string[];
  files: { filename: string; status: string; questions: number; answers: number; issues: string[] }[];
}

export interface SelfCheck {
  ok: boolean;
  checks: Record<string, boolean>;
  counts: Record<string, number>;
  missing_files: number[];
  open_issues: number;
  data_dir: string;
}

export interface SearchFilters {
  kinds: string[];
  language: string;
  yearFrom: string;
  yearTo: string;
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

export function searchUrl(q: string, f: SearchFilters): string {
  const p = new URLSearchParams({ q });
  f.kinds.forEach((k) => p.append("kinds", k));
  if (f.language) p.set("language", f.language);
  if (f.yearFrom) p.set("year_from", f.yearFrom);
  if (f.yearTo) p.set("year_to", f.yearTo);
  return `/search?${p.toString()}`;
}

export const api = {
  search: (q: string, f: SearchFilters) => getJson<SearchResponse>(searchUrl(q, f)),
  question: (id: number) => getJson<QuestionDetail>(`/questions/${id}`),
  documents: () => getJson<DocumentRow[]>("/documents"),
  page: (docId: number, page: number) => getJson<PageText>(`/documents/${docId}/pages/${page}`),
  fileUrl: (docId: number) => `${API_BASE}/documents/${docId}/file`,
  exams: () => getJson<ExamRow[]>("/exams"),
  examQuestions: (examId: number) => getJson<ExamQuestionRow[]>(`/exams/${examId}/questions`),
  issues: () => getJson<ImportIssue[]>("/import/issues"),
  selfCheck: () => getJson<SelfCheck>("/self-check"),
  importPaths: (paths: string[]) =>
    getJson<ImportResult>("/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paths }),
    }),
  // Problem Solver (types below, contract in docs/SOLVER.md)
  solve: (body: SolveRequest) =>
    getJson<SolveResponse>("/solve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  solverTemplates: () => getJson<SolverTemplateInfo[]>("/solver/templates"),
};

export const PROVENANCE_LABEL: Record<OfficialAnswer["provenance"], string> = {
  official_answer_key: "Official answer key",
  official_exam_solution: "Official worked solution",
};

// ---- Problem Solver (contract: docs/SOLVER.md) ----

export type Origin =
  | "official_solution"
  | "official_answer"
  | "course_source"
  | "verified_derivation"
  | "method_template"
  | "generated";

export interface SolverRef {
  label: string;
  kind: string;
  pitman_page: number | null;
  document_id: number | null;
  page: number | null;
}

export interface SolverValue {
  latex: string;
  text: string;
  float: number | null;
}

export interface SolverItem {
  text: string;
  origin: Origin;
  latex: string | null;
  refs: SolverRef[];
}

export interface SolverGiven {
  symbol: string;
  value: SolverValue | null;
  meaning: string;
  quote: string;
  origin: Origin;
}

export interface SolverStep {
  description: string;
  latex: string;
  substituted: string | null;
  value: SolverValue | null;
  origin: Origin;
}

export interface SolverFormula {
  name: string;
  latex: string;
  refs: SolverRef[];
  condition: string | null;
}

export interface SolverPageRef {
  document_id: number;
  filename: string;
  page: number;
}

export interface SolverMatch {
  question_id: number;
  exam: ExamRef;
  question_no: number;
  problem_no: number | null;
  language: string;
  confidence: "exact" | "likely";
  citation: Citation;
  options: { option_no: number; text: string }[];
}

export interface SolverCandidate {
  id: string;
  name_en: string;
  name_da: string;
  topic_code: string;
  score: number;
  cues: string[];
}

export interface SolverTemplateInfo {
  id: string;
  name_en: string;
  name_da: string;
  topic_code: string;
}

export type Agreement = "agrees" | "disagrees" | "no_official" | "not_computed";

export interface SolverSimilar {
  question_id: number;
  exam: ExamRef;
  question_no: number;
  snippet: string;
  same_type: boolean;
  reason: string;
  official_answer: number | null;
  solution: SolverPageRef | null;
}

export interface SolveResponse {
  input: { text: string; normalised: string };
  match: SolverMatch | null;
  source_page: SolverPageRef | null;
  candidates: SolverCandidate[];
  template: (SolverTemplateInfo & { refs: SolverRef[] }) | null;
  sections: {
    A: { items: SolverItem[] };
    B: {
      givens: SolverGiven[];
      asked: string | null;
      asked_meaning: string | null;
      complete: boolean;
      notes: string[];
    };
    C: { items: SolverItem[] };
    D: { formulas: SolverFormula[] };
    E: { official: (SolverPageRef & { text: string; origin: Origin })[]; steps: SolverStep[] };
    F: {
      result: { value: SolverValue; origin: Origin; matched_option: number | null } | null;
      official_answer: { option: number; sources: OfficialAnswer[] } | null;
      agreement: Agreement;
      traps: SolverItem[];
    };
    G: { similar: SolverSimilar[] };
  };
  warnings: string[];
}

export interface SolveRequest {
  text: string;
  question_id: number | null;
  template_id: string | null;
}
