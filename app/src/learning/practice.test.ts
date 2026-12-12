import { describe, expect, it } from "vitest";
import { EMPTY_FILTERS, filterQuery, filtersFromParams, filtersToParams } from "./practiceApi";

describe("practice deep links", () => {
  it("reads a chapter topic", () => {
    const f = filtersFromParams(new URLSearchParams("topic=4&difficulty=hard"));
    expect(f).toMatchObject({ chapter: "4", section: "", difficulty: "hard" });
  });
  it("reads a section topic and derives its chapter", () => {
    const f = filtersFromParams(new URLSearchParams("topic=4.2&difficulty=bogus"));
    expect(f).toMatchObject({ chapter: "4", section: "4.2", difficulty: "" });
  });
  it("round-trips through URL params", () => {
    const f = { ...EMPTY_FILTERS, chapter: "6", section: "6.4", language: "da", onlyWrong: true };
    expect(filtersFromParams(filtersToParams(f))).toEqual(f);
  });
});

describe("filterQuery", () => {
  it("sends the section over the chapter and repeats exclude", () => {
    const f = { ...EMPTY_FILTERS, chapter: "4", section: "4.2", examId: "3" };
    expect(filterQuery(f, { exclude: [1, 2] })).toBe("?section=4.2&exam_id=3&exclude=1&exclude=2");
    expect(filterQuery(EMPTY_FILTERS)).toBe("");
  });
});
