import { describe, expect, it } from "vitest";
import type { ImportIssue, JobFileResult } from "./api";
import {
  baseName,
  countByStatus,
  filterResults,
  formatBytes,
  groupIssues,
  mergePaths,
  pathKey,
  progressPct,
} from "./importHelpers";

describe("mergePaths", () => {
  it("dedupes Windows paths case-insensitively and ignores trailing separators", () => {
    const out = mergePaths(["C:\\Users\\me\\DTU"], ["c:\\users\\me\\dtu\\", "C:/Users/me/DTU", "D:\\x.pdf", " ", "D:\\x.pdf"]);
    expect(out).toEqual(["C:\\Users\\me\\DTU", "D:\\x.pdf"]);
  });
  it("keeps POSIX paths case-sensitive and preserves order", () => {
    expect(mergePaths([], ["/a/B.pdf", "/a/b.pdf", "/a/B.pdf/"])).toEqual(["/a/B.pdf", "/a/b.pdf"]);
    expect(pathKey("/tmp/x/")).toBe("/tmp/x");
  });
});

describe("baseName / formatBytes / progressPct", () => {
  it("formats", () => {
    expect(baseName("C:\\a\\eks17_12_20.pdf")).toBe("eks17_12_20.pdf");
    expect(baseName("/home/u/folder/")).toBe("folder");
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(progressPct(1, 4)).toBe(25);
    expect(progressPct(0, 0)).toBe(100);
  });
});

const issue = (id: number, severity: ImportIssue["severity"], filename: string, document_id: number | null): ImportIssue => ({
  id,
  severity,
  filename,
  document_id,
  message: `m${id}`,
  created_at: "2026-01-01T00:00:00+00:00",
});

describe("groupIssues", () => {
  it("groups by severity in fixed order, then by file, with counts", () => {
    const groups = groupIssues([
      issue(1, "info", "b.pdf", 2),
      issue(2, "review", "z.pdf", 3),
      issue(3, "review", "a.pdf", null),
      issue(4, "review", "z.pdf", 3),
      issue(5, "error", "bad.pdf", null),
    ]);
    expect(groups.map((g) => [g.severity, g.count])).toEqual([
      ["error", 1],
      ["review", 3],
      ["info", 1],
    ]);
    const review = groups[1]!;
    expect(review.files.map((f) => [f.filename, f.issues.length, f.document_id])).toEqual([
      ["a.pdf", 1, null],
      ["z.pdf", 2, 3],
    ]);
  });
  it("drops empty severities", () => {
    expect(groupIssues([issue(1, "info", "x", null)]).map((g) => g.severity)).toEqual(["info"]);
    expect(groupIssues([])).toEqual([]);
  });
});

const file = (filename: string, status: JobFileResult["status"], issues: string[] = []): JobFileResult => ({
  filename,
  path: `/src/${filename}`,
  status,
  document_id: null,
  questions: 0,
  answers: 0,
  issues,
});

describe("filterResults / countByStatus", () => {
  const files = [file("eks17_12_20.pdf", "imported"), file("Notes.xyz", "unsupported"), file("losn16.pdf", "imported", ["needs OCR"])];
  it("filters by status, issues and name", () => {
    expect(filterResults(files, "all", "").length).toBe(3);
    expect(filterResults(files, "imported", "").map((f) => f.filename)).toEqual(["eks17_12_20.pdf", "losn16.pdf"]);
    expect(filterResults(files, "with_issues", "").map((f) => f.filename)).toEqual(["losn16.pdf"]);
    expect(filterResults(files, "all", "notes").map((f) => f.filename)).toEqual(["Notes.xyz"]);
    expect(filterResults(files, "failed", "")).toEqual([]);
  });
  it("counts", () => {
    expect(countByStatus(files)).toEqual({ imported: 2, duplicate: 0, unsupported: 1, failed: 0 });
  });
});
