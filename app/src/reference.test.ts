import { describe, expect, it } from "vitest";
import type { DistributionEntry, FormulaEntry, ReferenceEntry } from "./api";
import { filterEntries, latexWords, norm, splitMath } from "./referenceSearch";

const base = {
  conditions: [],
  uses: [],
  example: { problem: "", steps: [], answer: "" },
  mistakes: [],
  related: [],
  pitman: [{ section: "4.2" }],
};

function dist(slug: string, name_en: string, name_da: string, notation: string, family = "continuous"): DistributionEntry {
  return {
    ...base,
    kind: "distribution",
    slug,
    name_en,
    name_da,
    family,
    notation,
    parameters: [],
    support: "",
    formulas: [],
    mean: "",
    variance: "",
  };
}

function formula(slug: string, name_en: string, aliases: string[] = []): FormulaEntry {
  return { ...base, kind: "formula", slug, name_en, name_da: null, aliases, family: "Conditioning", latex: "", variables: [] };
}

const ENTRIES: ReferenceEntry[] = [
  dist("binomial", "Binomial distribution", "Binomialfordeling", "\\text{Bin}(n,p)", "discrete"),
  dist("exponential", "Exponential distribution", "Eksponentialfordeling", "\\text{Exp}(\\lambda)"),
  dist("normal", "Normal distribution", "Normalfordeling", "\\mathcal{N}(\\mu,\\sigma^2)"),
  formula("normal-approximation-binomial", "Normal approximation to the binomial"),
  formula("bayes-rule", "Bayes' rule", ["Bayes formel"]),
];

const slugs = (q: string, kind: "all" | "distribution" | "formula" = "all") =>
  filterEntries(ENTRIES, q, kind).map((e) => e.slug);

describe("filterEntries", () => {
  it("returns everything in display order for an empty query", () => {
    expect(slugs("")).toEqual(ENTRIES.map((e) => e.slug));
  });
  it("matches name prefixes as you type", () => {
    expect(slugs("expo")).toEqual(["exponential"]);
    expect(slugs("bay")).toEqual(["bayes-rule"]);
  });
  it("ranks name-prefix matches above other matches", () => {
    expect(slugs("normal")[0]).toBe("normal");
    expect(slugs("normal")).toContain("normal-approximation-binomial");
  });
  it("matches Danish names and aliases, ignoring case and accents", () => {
    expect(slugs("eksponential")).toEqual(["exponential"]);
    expect(slugs("BAYES FORMEL")).toEqual(["bayes-rule"]);
  });
  it("matches notation words such as lambda", () => {
    expect(slugs("lambda")).toEqual(["exponential"]);
  });
  it("requires every word to match", () => {
    expect(slugs("binomial approx")).toEqual(["normal-approximation-binomial"]);
    expect(slugs("binomial zzz")).toEqual([]);
  });
  it("filters by kind", () => {
    expect(slugs("normal", "formula")).toEqual(["normal-approximation-binomial"]);
    expect(slugs("", "distribution")).toEqual(["binomial", "exponential", "normal"]);
  });
});

describe("norm and latexWords", () => {
  it("folds Danish letters", () => {
    expect(norm("Afhængighed på Øresund")).toBe("afhaengighed pa oresund");
  });
  it("extracts words from LaTeX", () => {
    expect(latexWords("\\text{Exp}(\\lambda)")).toEqual(["exp", "lambda"]);
  });
});

describe("splitMath", () => {
  it("splits inline math from text", () => {
    expect(splitMath("mean $1/\\lambda$ hours")).toEqual([
      { math: false, text: "mean " },
      { math: true, text: "1/\\lambda" },
      { math: false, text: " hours" },
    ]);
  });
  it("handles text without math and math only", () => {
    expect(splitMath("plain")).toEqual([{ math: false, text: "plain" }]);
    expect(splitMath("$x^2$")).toEqual([{ math: true, text: "x^2" }]);
  });
  it("keeps escaped dollars and unclosed dollars as text", () => {
    expect(splitMath("costs \\$5")).toEqual([{ math: false, text: "costs $5" }]);
    expect(splitMath("a $b")).toEqual([{ math: false, text: "a $b" }]);
  });
});
