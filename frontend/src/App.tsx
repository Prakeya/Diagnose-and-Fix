import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { DiagnosePage } from "./pages/DiagnosePage";
import { FixPage } from "./pages/FixPage";
import { ReportPage } from "./pages/ReportPage";
import { TestPage } from "./pages/TestPage";

export function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<Navigate to="/fix" replace />} />
            <Route path="/test" element={<TestPage />} />
            <Route path="/diagnose" element={<DiagnosePage />} />
            <Route path="/fix" element={<FixPage />} />
            <Route path="/report" element={<ReportPage />} />
            <Route path="*" element={<Navigate to="/fix" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  );
}

export default App;
