import { describe, expect, it } from "vitest";
import { type Flashcard, filterQuery, nextReviewLabel } from "./flashcardsApi";

const base: Flashcard = {
  id: 1, slug: "s", deck: "formula", topic_code: "4.2", front: "f", back: "b", reference: null,
  source: "seed", review: null, is_new: true, is_due: false,
};

describe("flashcards helpers", () => {
  it("builds filter queries without empty values", () => {
    expect(filterQuery({})).toBe("");
    expect(filterQuery({ deck: "formula", topic: "", q: "bayes" })).toBe("?deck=formula&q=bayes");
  });

  it("labels the next review", () => {
    const now = new Date("2026-12-01T12:00:00Z");
    expect(nextReviewLabel(base, now)).toBe("new");
    const review = { ease: 2.5, interval_days: 3, reps: 2, lapses: 0, last_reviewed_at: null, last_grade: 2 };
    expect(nextReviewLabel({ ...base, review: { ...review, due_at: "2026-12-01T11:00:00+00:00" } }, now)).toBe("due now");
    expect(nextReviewLabel({ ...base, review: { ...review, due_at: "2026-12-01T12:10:00+00:00" } }, now)).toBe("in 10 min");
    expect(nextReviewLabel({ ...base, review: { ...review, due_at: "2026-12-04T12:00:00+00:00" } }, now)).toBe("in 3 days");
  });
});
