import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ErrorNote, Panel } from "../components/ui";
import { useAsync } from "../useAsync";

const STATUS_STYLE: Record<string, string> = {
  full: "text-emerald-700",
  partial: "text-amber-700",
  none: "text-red-700",
};

export default function LibraryPage() {
  const { data, error, loading } = useAsync(() => api.documents(), []);
  const [kind, setKind] = useState("");
  const [text, setText] = useState("");
  const kinds = useMemo(() => [...new Set((data ?? []).map((d) => d.kind))].sort(), [data]);
  const rows = (data ?? []).filter(
    (d) =>
      (!kind || d.kind === kind) &&
      (!text || `${d.original_filename} ${d.identifier ?? ""} ${d.category}`.toLowerCase().includes(text.toLowerCase())),
  );

  if (error) return <ErrorNote error={error} />;
  return (
    <Panel
      title={`Document library (${rows.length} of ${data?.length ?? 0})`}
      right={
        <div className="flex gap-2 text-sm">
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Filter by name"
            className="rounded border border-slate-300 px-2 py-1"
          />
          <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded border border-slate-300 px-2 py-1">
            <option value="">All kinds</option>
            {kinds.map((k) => (
              <option key={k} value={k}>
                {k}
              </option>
            ))}
          </select>
        </div>
      }
    >
      {loading && <p className="text-sm text-slate-500">Loading…</p>}
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase text-slate-500">
          <tr>
            <th className="py-1">Document</th>
            <th>Category</th>
            <th>Pitman</th>
            <th>Lang</th>
            <th>Pages</th>
            <th>Text</th>
            <th title="1 = DTU website (highest), 7 = external">Priority</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((d) => (
            <tr key={d.id}>
              <td className="py-1">
                <Link to={`/library/${d.id}?page=1`} className="text-sky-700 hover:underline">
                  {d.identifier ?? d.original_filename}
                </Link>
                <div className="text-xs text-slate-400">{d.original_filename}</div>
              </td>
              <td>{d.category}</td>
              <td>{d.pitman_ref ?? ""}</td>
              <td>{d.language ?? ""}</td>
              <td>{d.page_count}</td>
              <td className={STATUS_STYLE[d.text_status]}>{d.text_status === "none" ? "needs OCR" : d.text_status}</td>
              <td>{d.source_priority}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}
