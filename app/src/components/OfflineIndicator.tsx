import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { readinessApi, type ReadinessReport } from "../api";
import { indicatorState, type Tone } from "../readiness";

export const POLL_MS = 30_000;

const TONE_CLASS: Record<Tone, string> = {
  green: "border-emerald-300 bg-emerald-50 text-emerald-800",
  amber: "border-amber-300 bg-amber-50 text-amber-900",
  red: "border-red-300 bg-red-50 text-red-800",
  grey: "border-slate-200 bg-slate-50 text-slate-500",
};

const DOT_CLASS: Record<Tone, string> = {
  green: "bg-emerald-500",
  amber: "bg-amber-500",
  red: "bg-red-600",
  grey: "bg-slate-300",
};

/** Poll the fast readiness check every 30 s; returns the latest report or error. */
export function useReadinessPoll(): { report: ReadinessReport | null; error: string | null } {
  const [report, setReport] = useState<ReadinessReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const tick = () =>
      readinessApi.readiness(false).then(
        (r) => {
          if (!live) return;
          setReport(r);
          setError(null);
        },
        (e: unknown) => live && setError(String(e instanceof Error ? e.message : e)),
      );
    void tick();
    const id = window.setInterval(() => void tick(), POLL_MS);
    return () => {
      live = false;
      window.clearInterval(id);
    };
  }, []);
  return { report, error };
}

/** Always-visible offline/readiness badge for the header; links to the Readiness page. */
export default function OfflineIndicator({ report, error }: { report: ReadinessReport | null; error: string | null }) {
  const s = indicatorState(report, error);
  const blocked = report?.network.count ?? 0;
  return (
    <Link
      to="/readiness"
      role="status"
      aria-live="polite"
      title={s.tooltip}
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium ${TONE_CLASS[s.tone]}`}
    >
      <span className={`inline-block h-2 w-2 rounded-full ${DOT_CLASS[s.tone]}`} aria-hidden />
      {s.label}
      {blocked > 0 && <span className="font-normal opacity-80">· {blocked} blocked</span>}
    </Link>
  );
}
