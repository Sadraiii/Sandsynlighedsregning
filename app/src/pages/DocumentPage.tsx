import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ErrorNote, OriginalLink, Panel } from "../components/ui";
import { useAsync } from "../useAsync";

export default function DocumentPage() {
  const docId = Number(useParams().id);
  const [params] = useSearchParams();
  const page = Math.max(1, Number(params.get("page") ?? "1"));
  const { data, error, loading } = useAsync(() => api.page(docId, page), [docId, page]);

  if (error) return <ErrorNote error={error} />;
  if (loading || !data) return <p className="text-sm text-slate-500">Loading…</p>;
  const nav = (p: number) => `/library/${docId}?page=${p}`;
  return (
    <Panel
      title={`${data.filename} · page ${data.page_no} of ${data.page_count}`}
      right={
        <div className="flex items-center gap-3 text-sm">
          {page > 1 && <Link to={nav(page - 1)} className="text-sky-700 hover:underline">← Previous</Link>}
          {page < data.page_count && <Link to={nav(page + 1)} className="text-sky-700 hover:underline">Next →</Link>}
          <OriginalLink docId={docId} page={page} />
        </div>
      }
    >
      {data.text.trim() ? (
        <p className="source-text">{data.text}</p>
      ) : (
        <p className="text-sm text-amber-800">
          This page has no text layer (scanned). Open the original to read it; it is listed in the import report for OCR.
        </p>
      )}
      <p className="mt-3 text-xs text-slate-400">Extracted with {data.text_method}. Always check formulas against the original.</p>
    </Panel>
  );
}
