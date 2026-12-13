import { api } from "../api";
import { useAsync } from "../useAsync";

/** Offline self-check summary; shown on every screen so problems are visible before the exam. */
export default function StatusBar() {
  const { data, error } = useAsync(() => api.selfCheck(), []);
  if (error) return <span className="text-xs text-red-700">Backend not reachable</span>;
  if (!data) return <span className="text-xs text-slate-400">Checking…</span>;
  const failed = Object.entries(data.checks).filter(([, ok]) => !ok).map(([k]) => k.replaceAll("_", " "));
  return (
    <span className={`text-xs ${data.ok ? "text-emerald-700" : "text-amber-700"}`} title={data.data_dir}>
      {data.ok ? "Offline ready" : `Check: ${failed.join(", ")}`} · {data.counts.source_document ?? 0} documents ·{" "}
      {data.counts.question ?? 0} questions · {data.counts.official_answer ?? 0} official answers
    </span>
  );
}
