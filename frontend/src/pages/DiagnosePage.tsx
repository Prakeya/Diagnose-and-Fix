import { Link } from "react-router-dom";
import { ArrowRight, Stethoscope } from "lucide-react";
import { SourceBadge } from "../components/SourceBadge";

/**
 * Integration slot owned by Role 2 (Diagnose, Compare & Data + Tamil Lead).
 * Kept cleanly separated inside src/pages/DiagnosePage.tsx so Role 2 can build
 * the failure-type x language grid and oracle replay panel without touching AppShell.
 */
export function DiagnosePage() {
  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 6 }}>
            <Stethoscope size={18} color="#0f766e" />
            <h2 className="card-title">Diagnose Screen — Role 2 Integration Slot</h2>
          </div>
          <p className="card-desc">
            Failure-type × language matrix with Tamil &amp; Tanglish highlighted, plus per-case
            oracle replay comparing original vs oracle-context answers.
          </p>
        </div>
        <SourceBadge source="evaluation_artifact" />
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
              <td className="mono">GET /api/runs/&#123;id&#125;/summary?arm=A|B|C|D</td>
              <td>Role 2</td>
              <td>Accuracy counts and Wilson confidence intervals by failure type and language.</td>
            </tr>
            <tr>
              <td className="mono">GET /api/cases/&#123;case_id&#125;</td>
              <td>Role 2</td>
              <td>Case details across arms A, B, C, and D (raw vs effective answers).</td>
            </tr>
            <tr>
              <td className="mono">GET /api/cases/&#123;case_id&#125;/diagnosis</td>
              <td>Role 2</td>
              <td>Original answer, oracle-replay answer, and root-cause explanation.</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div style={{ marginTop: 16, display: "flex", gap: 10, flexWrap: "wrap" }}>
        <Link to="/fix" className="btn btn-primary">
          Jump to Fix Comparison (Arm A–D)
          <ArrowRight size={14} />
        </Link>
        <Link to="/report" className="btn">
          View Executive Report
        </Link>
      </div>
    </div>
  );
}
