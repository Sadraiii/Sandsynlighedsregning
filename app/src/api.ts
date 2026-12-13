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

// --- Readiness and offline status (backend/dtu02405/readiness.py, api/readiness.py) ---

export type ReadinessStatus = "ok" | "warn" | "fail";

export interface ReadinessCheck {
  id: string;
  label: string;
  status: ReadinessStatus;
  message: string;
  details: Record<string, unknown>;
}

export interface BlockedAttempts {
  count: number;
  recent: { kind: string; target: string; at: string }[];
}

export interface ReadinessReport {
  status: ReadinessStatus;
  ok: boolean;
  full: boolean;
  generated_at: string;
  app_version: string;
  data_dir: string;
  summary: Record<ReadinessStatus, number>;
  counts: Record<string, number>;
  network: BlockedAttempts;
  checks: ReadinessCheck[];
}

export interface OfflineStatus {
  installed: boolean;
  patched: string[];
  env: Record<string, string | null>;
  blocked: BlockedAttempts;
}

export const readinessApi = {
  readiness: (full = false) => getJson<ReadinessReport>(`/readiness?full=${full}`),
  offline: () => getJson<OfflineStatus>("/offline"),
  reportMarkdown: async (full = false): Promise<string> => {
    const res = await fetch(`${API_BASE}/readiness/report.md?full=${full}`);
    if (!res.ok) throw new Error(`${res.status}: ${res.statusText}`);
    return res.text();
  },
};

// --- Import manager (backend/dtu02405/api/imports.py) ---

export interface PreviewFile {
  path: string;
  filename: string;
  size: number;
  supported: boolean;
  already_imported: boolean;
  document_id: number | null;
  kind: string;
  category: string;
  language: string | null;
  exam_key: string | null;
  identifier: string | null;
  pitman_ref: string | null;
  priority: number;
}

export interface ImportPreview {
  files: PreviewFile[];
  totals: { files: number; supported: number; unsupported: number; already_imported: number; new: number; bytes: number };
}

export type FileStatus = "imported" | "duplicate" | "unsupported" | "failed";

export interface JobFileResult {
  filename: string;
  path: string;
  status: FileStatus;
  document_id: number | null;
  questions: number;
  answers: number;
  issues: string[];
}

export interface JobSummary {
  imported: number;
  duplicates: number;
  unsupported: number;
  failed: number;
  questions: number;
  answers: number;
}

export interface ImportJob {
  id: string;
  state: "running" | "done" | "failed";
  total: number;
  done: number;
  current_file: string | null;
  files: JobFileResult[];
  summary: JobSummary | null;
  disagreements: string[];
  error: string | null;
}

export interface ImportSummary {
  documents: number;
  questions: number;
  answers: number;
  needs_ocr: number;
  failed: number;
  open_issues: Record<ImportIssue["severity"], number>;
  disagreements: string[];
  last_job: JobSummary | null;
}

const postJson = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const importApi = {
  preview: (paths: string[]) => getJson<ImportPreview>("/import/preview", postJson({ paths })),
  startJob: (paths: string[]) => getJson<ImportJob>("/import/jobs", postJson({ paths })),
  job: (id: string) => getJson<ImportJob>(`/import/jobs/${encodeURIComponent(id)}`),
  latestJob: () => getJson<ImportJob | null>("/import/jobs/latest"),
  summary: () => getJson<ImportSummary>("/import/summary"),
  resolveIssue: (id: number) => getJson<{ id: number; resolved: boolean }>(`/import/issues/${id}/resolve`, { method: "POST" }),
  reportCsv: async (): Promise<Blob> => {
    const res = await fetch(API_BASE + "/import/report.csv");
    if (!res.ok) throw new Error(`${res.status}: ${res.statusText}`);
    return res.blob();
  },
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
