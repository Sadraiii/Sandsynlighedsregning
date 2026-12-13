import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";

/** Render LaTeX to HTML; returns null when KaTeX cannot render it (caller shows the raw text). */
export function renderTex(latex: string, display = false): string | null {
  try {
    if (!latex.trim()) return null;
    const html = katex.renderToString(latex, { throwOnError: false, displayMode: display, strict: "ignore" });
    // throwOnError:false renders a red error span instead of throwing; show the raw source instead.
    return html.includes("katex-error") ? null : html;
  } catch {
    return null;
  }
}

/** LaTeX with KaTeX; falls back to the raw source in monospace. */
export function Tex({ latex, display = false, className = "" }: { latex: string; display?: boolean; className?: string }) {
  const html = useMemo(() => renderTex(latex, display), [latex, display]);
  if (html === null) return <code className={`source-text ${className}`}>{latex}</code>;
  const Tag = display ? "div" : "span";
  return <Tag className={`${display ? "overflow-x-auto py-1" : ""} ${className}`} dangerouslySetInnerHTML={{ __html: html }} />;
}
