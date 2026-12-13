import { describe, expect, it } from "vitest";
import { barWidth, pct, shortDate, signedPoints, trendLabel } from "./progressApi";

describe("progress helpers", () => {
  it("formats percentages and points", () => {
    expect(pct(0.3)).toBe("30%");
    expect(pct(null)).toBe("–");
    expect(signedPoints(4)).toBe("+4");
    expect(signedPoints(-0.333)).toBe("-0.33");
    expect(signedPoints(null)).toBe("–");
  });

  it("labels trends and clamps bars", () => {
    expect(trendLabel(null)).toBe("");
    expect(trendLabel(0.2)).toBe("▲ 20");
    expect(trendLabel(-0.3)).toBe("▼ 30");
    expect(trendLabel(0.01)).toBe("→");
    expect(barWidth(1.4)).toBe("100%");
    expect(barWidth(-1)).toBe("0%");
    expect(barWidth(0.5)).toBe("50%");
    expect(shortDate("2026-12-01T12:00:00+00:00")).toBe("2026-12-01");
  });
});
