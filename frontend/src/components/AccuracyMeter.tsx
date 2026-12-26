interface AccuracyMeterProps {
  baselinePct: number;
  selectedPct: number;
  accentColor: string;
  label?: string;
}

/**
 * Dual-layer progress hairline bar comparing Baseline Arm A (tick marker)
 * against the currently selected arm fill.
 */
export function AccuracyMeter({
  baselinePct,
  selectedPct,
  accentColor,
  label,
}: AccuracyMeterProps) {
  const clampedBase = Math.max(0, Math.min(100, baselinePct));
  const clampedSel = Math.max(0, Math.min(100, selectedPct));

  return (
    <div className="w-full" aria-label={label}>
      <div className="relative h-[5px] w-full overflow-hidden rounded-full bg-subtle">
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-muted/30 transition-[width] duration-500 ease-out"
          style={{ width: `${clampedBase}%` }}
        />
        <div
          className="absolute inset-y-0 left-0 rounded-full transition-[width] duration-500 ease-out"
          style={{ width: `${clampedSel}%`, backgroundColor: accentColor }}
        />
        <div
          className="absolute top-0 bottom-0 w-[2px] bg-ink"
          style={{ left: `calc(${clampedBase}% - 1px)` }}
          title={`Baseline Arm A: ${clampedBase.toFixed(1)}%`}
        />
      </div>
    </div>
  );
}
