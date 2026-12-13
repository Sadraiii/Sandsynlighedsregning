import { type FormEvent, useState } from "react";
import type { ImportPreview } from "../../api";
import { baseName, formatBytes } from "../../importHelpers";
import { chooseFiles, chooseFolders, inTauri } from "./tauri";

const KIND_STYLE: Record<string, string> = {
  exam: "bg-sky-100 text-sky-900",
  answer_key: "bg-emerald-100 text-emerald-900",
  exam_solution: "bg-emerald-100 text-emerald-900",
  other: "bg-slate-100 text-slate-600",
};

export function DropOverlay() {
  return (
    <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-sky-900/40 backdrop-blur-sm">
      <div className="rounded-xl border-4 border-dashed border-white bg-sky-800/80 px-12 py-10 text-center text-white shadow-xl">
        <p className="text-2xl font-semibold">Drop files or folders to add them</p>
        <p className="mt-2 text-sm text-sky-100">
          {inTauri ? "Folders are scanned recursively. Nothing is imported until you confirm." : "Browsers do not expose file paths; you will need to type the path."}
        </p>
      </div>
    </div>
  );
}

interface StagingProps {
  paths: string[];
  busy: boolean;
  note: string | null;
  onAdd: (paths: string[]) => void;
  onRemove: (path: string) => void;
  onClear: () => void;
  onError: (msg: string) => void;
}

export function Staging({ paths, busy, note, onAdd, onRemove, onClear, onError }: StagingProps) {
  const [typed, setTyped] = useState("");

  function addTyped(e: FormEvent) {
    e.preventDefault();
    if (!typed.trim()) return;
    onAdd([typed.trim()]);
    setTyped("");
  }

  async function pick(fn: () => Promise<string[]>) {
    try {
      onAdd(await fn());
    } catch (err) {
      onError(`File dialog failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="space-y-3">
      <div className="rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 p-4 text-center text-sm text-slate-600">
        {inTauri ? (
          <>
            <p>
              <span className="font-medium">Drag files or folders anywhere onto this window</span>, or
            </p>
            <div className="mt-2 flex justify-center gap-2">
              <button type="button" disabled={busy} onClick={() => pick(chooseFolders)} className="rounded bg-white px-3 py-1.5 font-medium shadow-sm ring-1 ring-slate-300 hover:bg-slate-100 disabled:opacity-50">
                Choose folder…
              </button>
              <button type="button" disabled={busy} onClick={() => pick(chooseFiles)} className="rounded bg-white px-3 py-1.5 font-medium shadow-sm ring-1 ring-slate-300 hover:bg-slate-100 disabled:opacity-50">
                Choose files…
              </button>
            </div>
          </>
        ) : (
          <p>
            Running in a browser: drag and drop and the file dialogs need the desktop app, because browsers do not reveal
            where a dropped file lives on disk. Type a file or folder path below instead.
          </p>
        )}
      </div>
      {note && <p className="rounded border border-amber-200 bg-amber-50 p-2 text-sm text-amber-900">{note}</p>}
      <form onSubmit={addTyped} className="flex gap-2">
        <input
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder="Or type a path: C:\Users\you\Documents\DTU-02405\sources"
          className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
          aria-label="File or folder path"
        />
        <button disabled={busy || !typed.trim()} className="rounded bg-slate-700 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50">
          Add
        </button>
      </form>
      {paths.length > 0 && (
        <div>
          <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
            <span>{paths.length} item{paths.length === 1 ? "" : "s"} staged</span>
            <button type="button" disabled={busy} onClick={onClear} className="underline hover:text-slate-800 disabled:opacity-50">
              Clear all
            </button>
          </div>
          <ul className="divide-y divide-slate-100 rounded border border-slate-200 text-sm">
            {paths.map((p) => (
              <li key={p} className="flex items-center gap-2 px-2 py-1">
                <span className="font-medium">{baseName(p)}</span>
                <span className="flex-1 truncate text-xs text-slate-500" title={p}>
                  {p}
                </span>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onRemove(p)}
                  className="rounded px-2 text-slate-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                  aria-label={`Remove ${p}`}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function PreviewTable({ preview }: { preview: ImportPreview }) {
  const t = preview.totals;
  return (
    <div>
      <p className="mb-2 text-sm">
        <span className="font-semibold">{t.files}</span> files ({formatBytes(t.bytes)}):{" "}
        <span className="text-emerald-700">{t.new} new</span>,{" "}
        <span className="text-slate-600">{t.already_imported} already imported</span>,{" "}
        <span className={t.unsupported ? "text-amber-700" : "text-slate-600"}>{t.unsupported} unsupported</span>.
      </p>
      <div className="max-h-80 overflow-auto rounded border border-slate-200">
        <table className="w-full text-left text-xs">
          <thead className="sticky top-0 bg-slate-100 text-slate-600">
            <tr>
              <th className="px-2 py-1">File</th>
              <th className="px-2 py-1">Will</th>
              <th className="px-2 py-1">Kind</th>
              <th className="px-2 py-1">Identifier</th>
              <th className="px-2 py-1">Lang</th>
              <th className="px-2 py-1">Pitman</th>
              <th className="px-2 py-1">Priority</th>
              <th className="px-2 py-1 text-right">Size</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {preview.files.map((f) => (
              <tr key={f.path} className={f.supported ? "" : "text-slate-400"}>
                <td className="px-2 py-1 font-medium" title={f.path}>
                  {f.filename}
                </td>
                <td className="px-2 py-1">
                  {!f.supported ? (
                    <span className="text-amber-700">skip (unsupported)</span>
                  ) : f.already_imported ? (
                    <span className="text-slate-500">skip (already imported)</span>
                  ) : (
                    <span className="text-emerald-700">import</span>
                  )}
                </td>
                <td className="px-2 py-1">
                  <span className={`rounded px-1.5 py-0.5 ${KIND_STYLE[f.kind] ?? "bg-violet-100 text-violet-900"}`}>{f.kind}</span>
                </td>
                <td className="px-2 py-1">{f.identifier ?? ""}{f.exam_key ? <span className="text-slate-400"> ({f.exam_key})</span> : null}</td>
                <td className="px-2 py-1">{f.language ?? ""}</td>
                <td className="px-2 py-1">{f.pitman_ref ?? ""}</td>
                <td className="px-2 py-1">{f.priority}</td>
                <td className="px-2 py-1 text-right tabular-nums">{formatBytes(f.size)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
