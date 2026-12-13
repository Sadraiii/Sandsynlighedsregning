import { describe, expect, it } from "vitest";
import {
  formatClock,
  formatDuration,
  keyAction,
  problemStart,
  type SessionQuestion,
  startsProblem,
  timerTone,
  unansweredCount,
} from "./examSimApi";

function sq(position: number, examId: number, problemNo: number | null, chosen: number | null = null): SessionQuestion {
  return {
    position,
    question_id: position,
    chosen_option: chosen,
    flagged: false,
    answered_at: null,
    question: {
      id: position,
      exam: { id: examId, label: "x", date: "2020-12-17" },
      question_no: position,
      problem_no: problemNo,
      language: "da",
      problem_text: "",
      stem_text: "",
      options: [],
      parse_ok: true,
      citation: { document_id: 1, filename: "f.pdf", page: 1 },
      difficulty: "unknown",
      pct_correct: null,
      topics: [],
      has_answer: true,
    },
  };
}

describe("exam simulator helpers", () => {
  it("formats the clock", () => {
    expect(formatClock(4 * 3600)).toBe("4:00:00");
    expect(formatClock(61)).toBe("1:01");
    expect(formatClock(-5)).toBe("0:00");
    expect(formatDuration(3 * 3600 + 12 * 60)).toBe("3 h 12 min");
    expect(formatDuration(45 * 60)).toBe("45 min");
  });

  it("colours the timer at 30 and 10 minutes", () => {
    expect(timerTone(31 * 60)).toBe("normal");
    expect(timerTone(30 * 60)).toBe("warning");
    expect(timerTone(10 * 60)).toBe("danger");
  });

  it("finds problem groups", () => {
    const qs = [sq(1, 1, 1), sq(2, 1, 2), sq(3, 1, 2), sq(4, 2, 2), sq(5, 2, null)];
    expect(qs.map((_, i) => startsProblem(qs, i))).toEqual([true, true, false, true, true]);
    expect(problemStart(qs, 2)).toBe(1);
    expect(unansweredCount([sq(1, 1, 1, 3), sq(2, 1, 1)])).toBe(1);
  });

  it("maps keys", () => {
    expect(keyAction("6")).toEqual({ kind: "select", option: 6 });
    expect(keyAction("7")).toBeNull();
    expect(keyAction("N")).toEqual({ kind: "next" });
    expect(keyAction("f")).toEqual({ kind: "flag" });
  });
});
