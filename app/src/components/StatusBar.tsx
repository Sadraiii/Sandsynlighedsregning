import OfflineIndicator, { useReadinessPoll } from "./OfflineIndicator";

/** Offline/readiness indicator plus library counts; shown on every screen so problems are visible before the exam. */
export default function StatusBar() {
  const { report, error } = useReadinessPoll();
  const c = report?.counts;
  return (
    <span className="flex flex-wrap items-center gap-2">
      <OfflineIndicator report={report} error={error} />
      {c && (
        <span className="text-xs text-slate-500">
          {c.source_document ?? 0} documents · {c.question ?? 0} questions · {c.official_answer ?? 0} official answers
        </span>
      )}
    </span>
  );
}
