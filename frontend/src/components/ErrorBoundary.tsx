import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

/**
 * Top-level React error boundary so no runtime exception can white-screen
 * the application during live demos or teammate screen integration.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    message: "",
  };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || "An unexpected rendering error occurred.",
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("[Diagnose/Fix ErrorBoundary]", error, info.componentStack);
  }

  handleReset = () => {
    this.setState({ hasError: false, message: "" });
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <div className="page-gutter flex min-h-dvh items-center justify-center bg-canvas py-12 text-ink">
        <div className="surface-card w-full max-w-lg rounded-xl border-t-3 border-t-bad p-6 sm:p-8">
          <div className="flex items-start gap-3">
            <AlertTriangle size={20} className="mt-0.5 shrink-0 text-bad" />
            <div className="space-y-2">
              <p className="label-mono text-bad">Render error caught</p>
              <h1 className="text-xl font-bold text-ink">This screen ran into an error</h1>
              <p className="font-mono text-xs break-words text-muted">{this.state.message}</p>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap gap-2.5">
            <button
              type="button"
              onClick={this.handleReset}
              className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white"
            >
              <RotateCcw size={14} />
              Retry view
            </button>
            <a
              href="/fix"
              className="inline-flex items-center rounded-lg border border-line bg-canvas px-4 py-2 text-sm font-semibold text-ink"
            >
              Return to Fix Workbench
            </a>
          </div>
        </div>
      </div>
    );
  }
}
