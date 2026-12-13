import { describe, expect, it } from "vitest";
import { searchUrl } from "./api";
import { agreedAnswer } from "./components/ui";

describe("searchUrl", () => {
  it("encodes the query and repeats kinds", () => {
    const url = searchUrl("på 1/5", { kinds: ["exam", "slides"], language: "da", yearFrom: "2015", yearTo: "" });
    expect(url).toBe("/search?q=p%C3%A5+1%2F5&kinds=exam&kinds=slides&language=da&year_from=2015");
  });
});

describe("agreedAnswer", () => {
  const base = { pct_correct: null, excerpt: "", citation: { document_id: 1, filename: "x.pdf", page: 1 } };
  it("returns the option when all official sources agree", () => {
    expect(
      agreedAnswer([
        { ...base, option: 5, provenance: "official_answer_key" },
        { ...base, option: 5, provenance: "official_exam_solution" },
      ]),
    ).toBe(5);
  });
  it("returns null when sources disagree or are missing", () => {
    expect(agreedAnswer([])).toBeNull();
    expect(
      agreedAnswer([
        { ...base, option: 5, provenance: "official_answer_key" },
        { ...base, option: 2, provenance: "official_exam_solution" },
      ]),
    ).toBeNull();
  });
});
