/**
 * Clean typographic brand mark — no generic icon-in-a-box.
 */
export function BrandMark({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-baseline gap-0.5 select-none">
      <span className="text-[17px] font-semibold tracking-tight text-ink">Diagnose</span>
      <span
        aria-hidden="true"
        className="mx-0.5 font-mono text-[17px] font-bold text-brand"
      >
        /
      </span>
      <span className="text-[17px] font-extrabold tracking-tight text-ink">Fix</span>
      {!compact && (
        <span className="ml-2.5 hidden border-l border-line-strong pl-2.5 font-mono text-[11px] text-muted sm:inline">
          RAG Evaluation
        </span>
      )}
    </span>
  );
}
