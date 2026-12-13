import { describe, expect, it } from "vitest";
import type { ReadinessCheck, ReadinessReport } from "./api";
import { formatDetail, indicatorState, reportFilename } from "./readiness";

function report(statuses: ReadinessCheck["status"][], blocked = 0): ReadinessReport {
  const checks = statuses.map((status, i) => ({ id: `c${i}`, label: `Check ${i}`, status, message: `m${i}`, details: {} }));
  const count = (s: string) => statuses.filter((x) => x === s).length;
  const worst = count("fail") ? "fail" : count("warn") ? "warn" : "ok";
  return {
    status: worst, ok: worst !== "fail", full: false, generated_at: "2026-12-12T10:30:00+00:00", app_version: "0.1.0",
    data_dir: "C:\\data", summary: { ok: count("ok"), warn: count("warn"), fail: count("fail") }, counts: {},
    network: { count: blocked, recent: [] }, checks,
  };
}

describe("indicatorState", () => {
  it("is green when every check passes", () => {
    expect(indicatorState(report(["ok", "ok"]), null)).toMatchObject({ tone: "green", label: "Offline · ready" });
  });
  it("counts warnings in amber and lists them in the tooltip", () => {
    const s = indicatorState(report(["ok", "warn", "warn"], 3), null);
    expect(s).toMatchObject({ tone: "amber", label: "Offline · 2 warnings" });
    expect(s.tooltip).toContain("WARN Check 1: m1");
    expect(s.tooltip).toContain("Network attempts blocked: 3");
  });
  it("is red when a check fails or the backend is unreachable", () => {
    expect(indicatorState(report(["warn", "fail"]), null)).toMatchObject({ tone: "red", label: "Not ready" });
    expect(indicatorState(null, "Failed to fetch")).toMatchObject({ tone: "red", label: "Backend not reachable" });
    expect(indicatorState(null, null).tone).toBe("grey");
  });
});

describe("report helpers", () => {
  it("builds a file name from the timestamp", () => {
    expect(reportFilename("2026-12-12T10:30:00+00:00")).toBe("readiness-2026-12-12T1030.md");
    expect(reportFilename("2026-12-12T10:30:00.123Z")).toBe("readiness-2026-12-12T1030.md");
  });
  it("formats nested details", () => {
    expect(formatDetail([{ filename: "a.pdf", pages: 2 }])).toBe("filename=a.pdf, pages=2");
    expect(formatDetail({ "17 Dec 2020": [1, 2] })).toBe("17 Dec 2020: 1, 2");
    expect(formatDetail(null)).toBe("—");
  });
});
