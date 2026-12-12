import katex from "katex";
import "katex/dist/katex.min.css";
import { useMemo } from "react";
import { splitMath } from "../referenceSearch";

/** Render LaTeX with KaTeX (bundled, no network). Errors render in red instead of throwing. */
export function Tex({ latex, display = false }: { latex: string; display?: boolean }) {
  const html = useMemo(
    () => katex.renderToString(latex, { displayMode: display, throwOnError: false, strict: "ignore" }),
    [latex, display],
  );
  return display ? (
    <div className="overflow-x-auto py-1" dangerouslySetInnerHTML={{ __html: html }} />
  ) : (
    <span dangerouslySetInnerHTML={{ __html: html }} />
  );
}

/** Plain text with inline $...$ math. */
export function MathText({ text }: { text: string }) {
  const parts = useMemo(() => splitMath(text), [text]);
  return (
    <>
      {parts.map((p, i) => (p.math ? <Tex key={i} latex={p.text} /> : <span key={i}>{p.text}</span>))}
    </>
  );
}
