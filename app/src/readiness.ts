// Pure helpers for the offline indicator and the Readiness page (unit-tested, no JSX).
import type { ReadinessReport, ReadinessStatus } from "./api";

export type Tone = "green" | "amber" | "red" | "grey";

export interface IndicatorState {
  tone: Tone;
  label: string;
  tooltip: string;
}

/** What the header indicator shows for the latest readiness report or fetch error. */
export function indicatorState(report: ReadinessReport | null, error: string | null): IndicatorState {
  if (error) {
    return {
      tone: "red",
      label: "Backend not reachable",
      tooltip: `The local backend did not answer (${error}). Start it with: python -m dtu02405 serve`,
    };
  }
  if (!report) return { tone: "grey", label: "Checking…", tooltip: "Running the readiness check" };
  const problems = report.checks.filter((c) => c.status !== "ok");
  const lines = [
    `Readiness: ${report.status.toUpperCase()} (checked ${report.generated_at})`,
    ...problems.map((c) => `${c.status === "fail" ? "FAIL" : "WARN"} ${c.label}: ${c.message}`),
    `Network attempts blocked: ${report.network.count}`,
    `Data folder: ${report.data_dir}`,
  ];
  const tooltip = lines.join("\n");
  if (report.status === "fail") return { tone: "red", label: "Not ready", tooltip };
  if (report.status === "warn") {
    const n = report.summary.warn;
    return { tone: "amber", label: `Offline · ${n} warning${n === 1 ? "" : "s"}`, tooltip };
  }
  return { tone: "green", label: "Offline · ready", tooltip };
}

export const STATUS_LABEL: Record<ReadinessStatus, string> = { ok: "OK", warn: "Warning", fail: "Fail" };

/** File name for a downloaded report, e.g. readiness-2026-12-12T1030.md. */
export function reportFilename(generatedAt: string): string {
  const stamp = generatedAt.replace(/[:]/g, "").replace(/\+.*$|Z$/, "").slice(0, 15);
  return `readiness-${stamp || "report"}.md`;
}

/** Render one details value as short text for the Readiness page. */
export function formatDetail(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    return value
      .map((v) =>
        v !== null && typeof v === "object"
          ? Object.entries(v as Record<string, unknown>)
              .map(([k, x]) => `${k}=${formatDetail(x)}`)
              .join(", ")
          : formatDetail(v),
      )
      .join("\n");
  }
  return Object.entries(value as Record<string, unknown>)
    .map(([k, x]) => `${k}: ${Array.isArray(x) ? x.join(", ") : formatDetail(x)}`)
    .join("\n");
}
