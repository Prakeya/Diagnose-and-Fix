import { Link } from "react-router-dom";
import { ArrowRight, Cpu, FlaskConical } from "lucide-react";
import { SourceBadge } from "../components/SourceBadge";

/**
 * Integration slot owned by Role 1 (Live Test & Pipeline Service).
 * Kept cleanly separated inside src/pages/TestPage.tsx so Role 1 can implement
 * the Test screen without modifying AppShell or Role 4 screens.
 */
export function TestPage() {
  return (
    <>
      <div className="card">
        <div className="card-header">
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 6 }}>
              <FlaskConical size={18} color="#0f766e" />
              <h2 className="card-title">Test Screen — Role 1 Integration Slot</h2>
            </div>
            <p className="card-desc">
              Suite picker, live multilingual question input (including Tamil &amp; Tanglish),
              single-worker progress states, and citation-backed answer cards.
            </p>
          </div>
          <SourceBadge source="live" />
        </div>

        <div className="banner info" style={{ marginBottom: 16 }}>
          <Cpu size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>CPU-only live execution rule:</strong> Live generation runs one query at a time
            (~28s on CPU). Pass fix selection via <span className="mono">arm</span> (
            <span className="mono">&quot;A&quot; | &quot;B&quot; | &quot;C&quot; | &quot;D&quot;</span>
            ), leave <span className="mono">fixes: null</span>, and display{" "}
            <span className="mono">repaired_answer</span> as the effective answer alongside raw{" "}
            <span className="mono">answer</span>.
          </div>
        </div>

        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Contract Endpoint</th>
                <th>Owner</th>
                <th>Purpose</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="mono">POST /api/query</td>
                <td>Role 1</td>
                <td>
                  Runs <span className="mono">run_pipeline(question, language, arm)</span> and
                  returns <span className="mono">source: &quot;live&quot;</span>.
                </td>
              </tr>
              <tr>
                <td className="mono">GET /api/runs</td>
                <td>Role 1</td>
                <td>Lists stored baseline run artifacts under artifacts/part_b/.</td>
              </tr>
              <tr>
                <td className="mono">POST /api/runs · GET /api/runs/&#123;id&#125;</td>
                <td>Role 1</td>
                <td>Starts a queued suite run and polls live job progress states.</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div style={{ marginTop: 16, display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link to="/fix" className="btn btn-primary">
            Explore Fix Comparison (Arm A–D)
            <ArrowRight size={14} />
          </Link>
          <Link to="/report" className="btn">
            View Executive Report
          </Link>
        </div>
      </div>
    </>
  );
}
