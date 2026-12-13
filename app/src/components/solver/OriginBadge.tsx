import type { Origin } from "../../api";
import { ORIGIN_ORDER, originMeta } from "./helpers";

export function OriginBadge({ origin }: { origin: Origin | string }) {
  const m = originMeta(origin);
  return (
    <span className={`inline-block shrink-0 whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${m.className}`}>
      {m.label}
    </span>
  );
}

export function OriginLegend() {
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
      <span className="mr-1">Origin of each item:</span>
      {ORIGIN_ORDER.map((o) => (
        <OriginBadge key={o} origin={o} />
      ))}
    </div>
  );
}
