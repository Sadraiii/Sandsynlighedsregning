import { describe, expect, it } from "vitest";
import { API_BASE } from "./api";
import { renderTex } from "./components/solver/Tex";
import {
  DRAFT_KEY,
  ORIGIN_META,
  approx,
  loadDraft,
  loadRequest,
  originMeta,
  pdfPageUrl,
  questionToText,
  saveDraft,
  saveRequest,
} from "./components/solver/helpers";

function memoryStorage() {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    m,
  };
}

describe("origin labels", () => {
  it("match the docs/SOLVER.md table", () => {
    expect(ORIGIN_META.official_solution.label).toBe("Official solution");
    expect(ORIGIN_META.official_answer.label).toBe("Official answer");
    expect(ORIGIN_META.course_source.label).toBe("Course reference");
    expect(ORIGIN_META.verified_derivation.label).toBe("Verified derivation");
    expect(ORIGIN_META.method_template.label).toBe("Method template");
    expect(ORIGIN_META.generated.label).toBe("Generated, unverified");
  });
  it("use the agreed colours", () => {
    expect(ORIGIN_META.official_solution.className).toContain("emerald");
    expect(ORIGIN_META.official_answer.className).toContain("emerald");
    expect(ORIGIN_META.course_source.className).toContain("sky");
    expect(ORIGIN_META.verified_derivation.className).toContain("violet");
    expect(ORIGIN_META.method_template.className).toContain("slate");
    expect(ORIGIN_META.generated.className).toContain("amber");
  });
  it("never shows an unknown origin as official", () => {
    expect(originMeta("something_new")).toEqual({ label: "something_new", className: expect.stringContaining("amber") });
  });
});

describe("pdfPageUrl", () => {
  it("points at the original file with a page fragment", () => {
    expect(pdfPageUrl(7, 3)).toBe(`${API_BASE}/documents/7/file#page=3`);
    expect(pdfPageUrl(7, null)).toBe(`${API_BASE}/documents/7/file`);
  });
});

describe("persistence", () => {
  it("keeps and clears the pasted text", () => {
    const s = memoryStorage();
    expect(loadDraft(s)).toBe("");
    saveDraft("P(A)=1/3", s);
    expect(s.m.get(DRAFT_KEY)).toBe("P(A)=1/3");
    expect(loadDraft(s)).toBe("P(A)=1/3");
    saveDraft("", s);
    expect(loadDraft(s)).toBe("");
  });
  it("round-trips the last request and rejects junk", () => {
    const s = memoryStorage();
    saveRequest({ text: "x", question_id: 4, template_id: null }, s);
    expect(loadRequest(s)).toEqual({ text: "x", question_id: 4, template_id: null });
    s.setItem("solver.request", "{not json");
    expect(loadRequest(s)).toBeNull();
    s.setItem("solver.request", JSON.stringify({ text: "  " }));
    expect(loadRequest(s)).toBeNull();
    saveRequest(null, s);
    expect(loadRequest(s)).toBeNull();
  });
});

describe("questionToText", () => {
  it("joins problem text, stem and numbered options", () => {
    expect(
      questionToText({
        problem_text: "En pendler ...",
        stem_text: "Hvad er sandsynligheden?",
        options: [
          { option_no: 1, text: "1/3" },
          { option_no: 2, text: "1/15" },
        ],
      }),
    ).toBe("En pendler ...\nHvad er sandsynligheden?\n1 1/3\n2 1/15");
  });
});

describe("approx", () => {
  it("formats to 4 significant digits", () => {
    expect(approx(1 / 15)).toBe("0.06667");
    expect(approx(null)).toBeNull();
    expect(approx(Number.NaN)).toBeNull();
  });
});

describe("renderTex", () => {
  it("renders valid LaTeX and falls back (null) on errors", () => {
    expect(renderTex("\\frac{1}{15}")).toContain("katex");
    expect(renderTex("\\frac{1}{")).toBeNull();
    expect(renderTex("")).toBeNull();
  });
});
