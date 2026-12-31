import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { SlidersHorizontal } from "lucide-react";
import { fetchHealth, fetchSuites } from "../api/client";
import type { HealthResponse, SuiteItem } from "../api/types";
import { BrandMark } from "./BrandMark";
import { RollText } from "./RollText";
import { SystemDrawer } from "./SystemDrawer";
import { ThemeToggle } from "./ThemeToggle";

const NAV_LINKS = [
  { to: "/test", label: "Test" },
  { to: "/diagnose", label: "Diagnose" },
  { to: "/fix", label: "Fix" },
  { to: "/report", label: "Report" },
];

export function AppShell() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [suites, setSuites] = useState<SuiteItem[]>([]);
  const [healthOffline, setHealthOffline] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const probeHealth = useCallback(() => {
    const controller = new AbortController();
    Promise.allSettled([fetchHealth(controller.signal), fetchSuites(controller.signal)]).then(
      ([healthRes, suitesRes]) => {
        if (controller.signal.aborted) return;
        if (healthRes.status === "fulfilled") {
          setHealth(healthRes.value);
          setHealthOffline(false);
        } else {
          setHealth(null);
          setHealthOffline(true);
        }
        if (suitesRes.status === "fulfilled") {
          setSuites(suitesRes.value.suites);
        } else {
          setSuites([]);
        }
      },
    );
    return () => controller.abort();
  }, []);

  useEffect(() => {
    return probeHealth();
  }, [probeHealth]);

  const evalCount = health?.artifacts.evaluation_count ?? 0;

  return (
    <div className="flex min-h-dvh flex-col bg-canvas text-ink">
      <a
        href="#main"
        className="sr-only-focusable z-[60] rounded-md bg-ink px-4 py-2 text-sm font-medium text-canvas focus:top-3 focus:left-4"
      >
        Skip to content
      </a>

      <header
        className="no-print page-gutter sticky top-0 z-40 border-b border-line backdrop-blur-md"
        style={{ backgroundColor: "var(--df-header-bg)" }}
      >
        <div className="mx-auto flex h-15 max-w-7xl items-center justify-between gap-6">
          <Link to="/fix" className="shrink-0" aria-label="Diagnose / Fix home">
            <BrandMark />
          </Link>

          {/* Clean underline tab navigation */}
          <nav aria-label="Primary" className="hidden h-full items-stretch gap-7 md:flex">
            {NAV_LINKS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `inline-flex items-center border-b-2 text-sm font-medium transition-colors ${
                    isActive
                      ? "border-brand font-semibold text-ink"
                      : "border-transparent text-muted hover:border-line-strong hover:text-ink"
                  }`
                }
              >
                <RollText text={item.label} />
              </NavLink>
            ))}
          </nav>

          {/* Right utility controls */}
          <div className="flex items-center gap-2">
            <ThemeToggle />

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open system status drawer"
              className="fx-fill inline-flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-3 text-sm font-medium text-ink"
            >
              <SlidersHorizontal size={14} className="text-muted" />
              <span className="hidden sm:inline">System</span>
              <span className="border-l border-line pl-2 font-mono text-xs text-muted">
                {health ? `${evalCount}` : healthOffline ? "off" : "…"}
              </span>
            </button>
          </div>
        </div>

        {/* Mobile tab strip */}
        <nav
          aria-label="Mobile navigation"
          className="mx-auto flex max-w-7xl items-center gap-5 overflow-x-auto border-t border-line/60 md:hidden"
        >
          {NAV_LINKS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `shrink-0 border-b-2 py-2.5 text-xs font-semibold transition-colors ${
                  isActive
                    ? "border-brand text-ink"
                    : "border-transparent text-muted hover:text-ink"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </header>

      <main id="main" tabIndex={-1} className="flex-1 outline-none">
        <Outlet />
      </main>

      <footer className="no-print page-gutter mt-16 border-t border-line bg-surface">
        <div className="mx-auto flex max-w-7xl flex-col gap-5 py-7 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <BrandMark compact />
            <p className="text-xs text-muted">
              GHCI 27 Hackathon · PS3 (Break the Machine) · Multilingual RAG Diagnostic Suite
            </p>
          </div>
          <nav aria-label="Footer">
            <ul className="flex flex-wrap gap-6 text-sm text-ink-2">
              {NAV_LINKS.map((item) => (
                <li key={item.to}>
                  <Link to={item.to} className="transition-colors hover:text-brand">
                    <RollText text={item.label} />
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        </div>
      </footer>

      <SystemDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        health={health}
        suites={suites}
        offline={healthOffline}
        onRefreshHealth={probeHealth}
      />
    </div>
  );
}
