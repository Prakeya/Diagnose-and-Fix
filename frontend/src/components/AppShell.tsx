import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  Activity,
  FileText,
  FlaskConical,
  Stethoscope,
  Wrench,
} from "lucide-react";
import { fetchHealth } from "../api/client";
import type { HealthResponse } from "../api/types";

interface NavItem {
  to: string;
  step: string;
  label: string;
  title: string;
  subtitle: string;
  icon: typeof FlaskConical;
}

const NAV_ITEMS: NavItem[] = [
  {
    to: "/test",
    step: "01",
    label: "Test",
    title: "Live & Suite Testing",
    subtitle: "Run a test suite or ask a single live question (Role 1)",
    icon: FlaskConical,
  },
  {
    to: "/diagnose",
    step: "02",
    label: "Diagnose",
    title: "Failure & Oracle Diagnosis",
    subtitle: "Inspect failure types across languages with oracle replay (Role 2)",
    icon: Stethoscope,
  },
  {
    to: "/fix",
    step: "03",
    label: "Fix",
    title: "Verification & Repair Comparison",
    subtitle: "Compare frozen experimental arms A through D before and after fixes (Role 4)",
    icon: Wrench,
  },
  {
    to: "/report",
    step: "04",
    label: "Report",
    title: "Executive Diagnostic Report",
    subtitle: "Plain-language summary for non-experts with HTML & Print-to-PDF export (Role 4)",
    icon: FileText,
  },
];

export function AppShell() {
  const location = useLocation();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthOffline, setHealthOffline] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetchHealth(controller.signal)
      .then((res) => {
        setHealth(res);
        setHealthOffline(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setHealth(null);
          setHealthOffline(true);
        }
      });
    return () => controller.abort();
  }, []);

  const currentNav =
    NAV_ITEMS.find((item) => location.pathname.startsWith(item.to)) ?? NAV_ITEMS[2];

  return (
    <div className="app-shell">
      <aside className="sidebar no-print" aria-label="Main navigation">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <Activity size={18} />
          </div>
          <div>
            <div className="brand-title">Diagnose-and-Fix</div>
            <div className="brand-sub">Multilingual RAG Audit</div>
          </div>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              >
                <span className="nav-item-left">
                  <Icon size={16} />
                  <span>{item.label}</span>
                </span>
                <span className="nav-step">{item.step}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="health-pill" title="Backend /api/health status">
            <span
              className={`health-dot ${health ? "ok" : healthOffline ? "offline" : ""}`}
            />
            <span>
              {health
                ? `API Online (${health.artifacts.evaluation_count} eval${
                    health.artifacts.evaluation_count === 1 ? "" : "s"
                  })`
                : healthOffline
                  ? "API Offline · Sample Mode"
                  : "Checking API..."}
            </span>
          </div>
          <div>GHCI 27 · PS3 · CPU-only RAG</div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar no-print">
          <div className="topbar-title-group">
            <h1 className="topbar-title">{currentNav.title}</h1>
            <p className="topbar-subtitle">{currentNav.subtitle}</p>
          </div>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
