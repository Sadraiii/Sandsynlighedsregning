import type { SolverRef } from "../../api";
import { CitationLink } from "../ui";

/** Source references: imported documents link to the indexed page, book pages are plain labels. */
export function Refs({ refs }: { refs: SolverRef[] }) {
  if (refs.length === 0) return null;
  return (
    <span className="text-xs text-slate-500">
      {refs.map((r, i) => (
        <span key={`${r.label}-${i}`}>
          {i > 0 && " · "}
          {r.document_id !== null ? (
            <CitationLink c={{ document_id: r.document_id, filename: r.label, page: r.page ?? 1 }} label={r.label} />
          ) : (
            r.label
          )}
        </span>
      ))}
    </span>
  );
}
