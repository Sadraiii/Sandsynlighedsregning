// Pure helpers for the reference page: client-side filtering/ranking and $...$ splitting.
import type { ReferenceEntry, ReferenceKind } from "./api";

export type KindFilter = "all" | ReferenceKind;

/** Lowercase, strip diacritics, and map Danish letters so "fordeling"/"æ" match loosely. */
export function norm(s: string): string {
  return s
    .toLowerCase()
    .replace(/æ/g, "ae")
    .replace(/ø/g, "o")
    .replace(/å/g, "a")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "");
}

/** Words of a LaTeX string, e.g. "\\text{Exp}(\\lambda)" -> ["exp", "lambda"]. */
export function latexWords(latex: string): string[] {
  return norm(latex.replace(/\\(text|mathrm|operatorname)\b/g, " ").replace(/\\/g, " "))
    .split(/[^a-z0-9]+/)
    .filter((w) => w.length > 0);
}

function words(s: string): string[] {
  return norm(s).split(/[^a-z0-9]+/).filter((w) => w.length > 0);
}

/** Score an entry against the query tokens; 0 means "no match". Higher is better. */
export function scoreEntry(e: ReferenceEntry, query: string): number {
  const tokens = words(query);
  if (tokens.length === 0) return 1;
  const names = [e.name_en, e.name_da ?? "", ...(e.aliases ?? [])].map(norm);
  const nameWords = names.flatMap((n) => n.split(/[^a-z0-9]+/).filter(Boolean));
  const otherWords = [
    ...words(e.slug.replace(/-/g, " ")),
    ...words(e.family),
    ...(e.kind === "distribution" ? latexWords(e.notation) : []),
  ];
  const q = norm(query.trim());
  let score = 0;
  // Whole query is a prefix of a name: strongest signal.
  if (names.some((n) => n.startsWith(q))) score += 100;
  for (const t of tokens) {
    if (nameWords.some((w) => w === t)) score += 20;
    else if (nameWords.some((w) => w.startsWith(t))) score += 12;
    else if (otherWords.some((w) => w.startsWith(t))) score += 6;
    else if (names.some((n) => n.includes(t))) score += 3;
    else return 0; // every token must match somewhere
  }
  return score;
}

/** Filter by kind and query, ranked by score; ties keep the original (display) order. */
export function filterEntries(entries: ReferenceEntry[], query: string, kind: KindFilter): ReferenceEntry[] {
  return entries
    .map((e, i) => ({ e, i, s: kind === "all" || e.kind === kind ? scoreEntry(e, query) : 0 }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s || a.i - b.i)
    .map((x) => x.e);
}

export type TextPart = { math: false; text: string } | { math: true; text: string };

/** Split "mean $1/\\lambda$ hours" into text and inline-math parts. "\\$" is a literal dollar. */
export function splitMath(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let buf = "";
  let inMath = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i]!;
    if (c === "\\" && text[i + 1] === "$") {
      buf += inMath ? "\\$" : "$";
      i++;
      continue;
    }
    if (c === "$") {
      if (buf) parts.push({ math: inMath, text: buf });
      buf = "";
      inMath = !inMath;
      continue;
    }
    buf += c;
  }
  if (inMath) {
    // Unclosed $: treat it as literal text.
    const prev = parts.length > 0 && !parts[parts.length - 1]!.math ? parts.pop()!.text : "";
    parts.push({ math: false, text: prev + "$" + buf });
  } else if (buf) {
    parts.push({ math: false, text: buf });
  }
  return parts;
}
