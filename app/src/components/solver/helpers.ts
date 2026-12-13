// Pure helpers for the Problem Solver (tested in src/solver.test.ts).
import { api, type Origin, type QuestionDetail, type SolveRequest } from "../../api";

export interface OriginMeta {
  label: string;
  /** Tailwind classes for the badge. */
  className: string;
}

/** Origin -> label and colour, exactly per the table in docs/SOLVER.md. */
export const ORIGIN_META: Record<Origin, OriginMeta> = {
  official_solution: { label: "Official solution", className: "bg-emerald-100 text-emerald-900 ring-emerald-300" },
  official_answer: { label: "Official answer", className: "bg-emerald-100 text-emerald-900 ring-emerald-300" },
  course_source: { label: "Course reference", className: "bg-sky-100 text-sky-900 ring-sky-300" },
  verified_derivation: { label: "Verified derivation", className: "bg-violet-100 text-violet-900 ring-violet-300" },
  method_template: { label: "Method template", className: "bg-slate-100 text-slate-700 ring-slate-300" },
  generated: { label: "Generated, unverified", className: "bg-amber-100 text-amber-900 ring-amber-300" },
};

export const ORIGIN_ORDER: Origin[] = [
  "official_solution",
  "official_answer",
  "course_source",
  "verified_derivation",
  "method_template",
  "generated",
];

/** Label for an origin; unknown values (newer backend) are shown as-is, never as official. */
export function originMeta(origin: string): OriginMeta {
  return (
    (ORIGIN_META as Record<string, OriginMeta | undefined>)[origin] ?? {
      label: origin,
      className: "bg-amber-100 text-amber-900 ring-amber-300",
    }
  );
}

/** URL of one page of an original PDF, for the embedded viewer. */
export function pdfPageUrl(documentId: number, page: number | null | undefined): string {
  return api.fileUrl(documentId) + (page ? `#page=${page}` : "");
}

/** The text the solver receives when opened from an archive question. */
export function questionToText(q: Pick<QuestionDetail, "problem_text" | "stem_text" | "options">): string {
  const parts = [q.problem_text.trim(), q.stem_text.trim()].filter(Boolean);
  const options = q.options.map((o) => `${o.option_no} ${o.text.trim()}`);
  return [...parts, ...options].join("\n");
}

// ---- Persistence of the pasted text and the last request (sessionStorage) ----

export const DRAFT_KEY = "solver.draft";
export const REQUEST_KEY = "solver.request";

type KV = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function storage(): KV | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
}

export function loadDraft(s: KV | null = storage()): string {
  return s?.getItem(DRAFT_KEY) ?? "";
}

export function saveDraft(text: string, s: KV | null = storage()): void {
  if (!s) return;
  if (text) s.setItem(DRAFT_KEY, text);
  else s.removeItem(DRAFT_KEY);
}

export function loadRequest(s: KV | null = storage()): SolveRequest | null {
  const raw = s?.getItem(REQUEST_KEY);
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as Partial<SolveRequest>;
    if (typeof v.text !== "string" || !v.text.trim()) return null;
    return {
      text: v.text,
      question_id: typeof v.question_id === "number" ? v.question_id : null,
      template_id: typeof v.template_id === "string" && v.template_id ? v.template_id : null,
    };
  } catch {
    return null;
  }
}

export function saveRequest(req: SolveRequest | null, s: KV | null = storage()): void {
  if (!s) return;
  if (req) s.setItem(REQUEST_KEY, JSON.stringify(req));
  else s.removeItem(REQUEST_KEY);
}

/** Format a float approximation for display next to an exact value. */
export function approx(f: number | null | undefined): string | null {
  if (f === null || f === undefined || !Number.isFinite(f)) return null;
  return Number(f.toPrecision(4)).toString();
}
