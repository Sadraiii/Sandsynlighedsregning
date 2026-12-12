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
};

export const PROVENANCE_LABEL: Record<OfficialAnswer["provenance"], string> = {
  official_answer_key: "Official answer key",
  official_exam_solution: "Official worked solution",
};

// ---- Formula and distribution reference (Phase 3) ----

export interface PitmanCitation {
  section: string;
  note?: string;
}

export interface ConventionNote {
  source: string;
  text: string;
  severity: "warning" | "info";
}

export interface WorkedExample {
  problem: string;
  steps: string[];
  answer: string;
}

interface ReferenceBase {
  slug: string;
  name_en: string;
  name_da: string | null;
  aliases?: string[];
  family: string;
  conditions: string[];
  uses: string[];
  example: WorkedExample;
  mistakes: string[];
  related: string[];
  pitman: PitmanCitation[];
  other_conventions?: ConventionNote[];
  related_entries?: { slug: string; name_en: string; kind: ReferenceKind }[];
}

export interface DistributionEntry extends ReferenceBase {
  kind: "distribution";
  notation: string;
  parameters: { symbol: string; name: string; constraint: string }[];
  support: string;
  formulas: { label: string; latex: string }[];
  mean: string;
  variance: string;
  sd?: string;
}

export interface FormulaEntry extends ReferenceBase {
  kind: "formula";
  latex: string;
  extra_latex?: { label: string; latex: string }[];
  variables: { symbol: string; meaning: string }[];
}

export type ReferenceEntry = DistributionEntry | FormulaEntry;
export type ReferenceKind = ReferenceEntry["kind"];

export const referenceApi = {
  referenceAll: () => getJson<ReferenceEntry[]>("/reference?full=true"),
  referenceEntry: (slug: string) => getJson<ReferenceEntry>(`/reference/${encodeURIComponent(slug)}`),
};
