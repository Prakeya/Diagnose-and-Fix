import { describe, expect, it } from "vitest";
import { CONTRACT_COMPARE_FIXTURE } from "../api/contractFixtures";
import {
  buildReportFromCompare,
  buildStandaloneReportHtml,
  formatDeltaPp,
  formatPct,
  formatWilsonCi,
  wilsonInterval,
} from "./reportBuilder";

describe("wilsonInterval", () => {
  it("returns null for empty or out-of-range inputs", () => {
    expect(wilsonInterval(0, 0)).toBeNull();
    expect(wilsonInterval(-1, 10)).toBeNull();
    expect(wilsonInterval(11, 10)).toBeNull();
  });

  it("stays strictly inside [0, 1] and matches expected 95% bounds for 85/90", () => {
    const full = wilsonInterval(10, 10);
    expect(full).not.toBeNull();
    expect(full!.low).toBeGreaterThan(0.65);
    expect(full!.high).toBeCloseTo(1, 10);

    const armD = wilsonInterval(85, 90);
    expect(armD).not.toBeNull();
    expect(armD!.low).toBeCloseTo(0.8764, 3);
    expect(armD!.high).toBeCloseTo(0.976, 3);
    expect(formatWilsonCi(armD)).toBe("87.6%–97.6%");
  });
});

describe("buildReportFromCompare", () => {
  it("generates accurate plain-language report with Tamil & Tanglish prioritized", () => {
    const report = buildReportFromCompare(CONTRACT_COMPARE_FIXTURE);

    expect(report.source).toBe("evaluation_artifact");
    expect(report.recommended_arm).toBe("D");
    expect(report.total_cases).toBe(90);
    expect(report.executive_summary.headline).toContain("78.9%");
    expect(report.executive_summary.headline).toContain("94.4%");
    expect(report.executive_summary.headline).toContain("+15.6 pp");

    const armD = report.arm_comparison.find((r) => r.arm === "D");
    expect(armD?.wilson_95).not.toBeNull();
    expect(armD?.unsafe_answers_on_abstain_expected).toBe(0);

    // Tamil and Tanglish must be pinned first and highlighted
    expect(report.language_highlights[0].highlighted).toBe(true);
    expect(report.language_highlights[1].highlighted).toBe(true);
  });

  it("renders safe standalone HTML with SVG chart, 95% CI, and escaped fields", () => {
    const report = buildReportFromCompare({
      ...CONTRACT_COMPARE_FIXTURE,
      evaluation_id: "eval_<script>alert(1)</script>",
    });
    const html = buildStandaloneReportHtml(report);

    expect(html).not.toContain("<script>");
    expect(html).toContain("eval_&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).toContain("<svg");
    expect(html).toContain("95% CI:");
    expect(html).toContain("Honest Limitations");
    expect(html).toContain(CONTRACT_COMPARE_FIXTURE.cases_sha256);
  });
});

describe("format helpers", () => {
  it("formats percentages and percentage-point deltas cleanly", () => {
    expect(formatPct(null)).toBe("N/A");
    expect(formatPct(0.94444)).toBe("94.4%");
    expect(formatDeltaPp(15.55)).toBe("+15.6 pp");
    expect(formatDeltaPp(-30.8)).toBe("-30.8 pp");
    expect(formatDeltaPp(0)).toBe("0.0 pp");
  });
});
