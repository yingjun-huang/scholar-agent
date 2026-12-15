import type { PaperTooltipData } from './usePaperTooltip';

export function PaperTitleTooltipPortal({ tooltip }: { tooltip: PaperTooltipData | null }) {
  if (!tooltip) return null;
  return (
    <div
      role="tooltip"
      style={{
        position: 'fixed',
        left: tooltip.left,
        top: tooltip.top,
        zIndex: 60,
        pointerEvents: 'none',
      }}
      className="max-w-[420px] rounded-lg border border-[var(--color-border-strong)] bg-[var(--surface)] px-3.5 py-2.5 text-xs shadow-[var(--shadow-lg)] backdrop-blur-md"
    >
      <p className="font-semibold leading-5 text-[var(--color-ink)]">{tooltip.title}</p>
      {tooltip.meta && <p className="mt-1 text-[11px] leading-4 text-[var(--color-ink-mute)]">{tooltip.meta}</p>}
    </div>
  );
}
