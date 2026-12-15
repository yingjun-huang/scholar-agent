import { useCallback, useEffect, useState } from 'react';

export interface PaperTooltipData {
  title: string;
  meta?: string;
  left: number;
  top: number;
}

export function usePaperTooltip() {
  const [tooltip, setTooltip] = useState<PaperTooltipData | null>(null);

  const showTooltip = useCallback((el: HTMLElement, title: string, meta?: string) => {
    if (!title.trim()) return;
    const rect = el.getBoundingClientRect();
    const maxW = 420;
    const margin = 12;
    const left = Math.min(Math.max(margin, rect.left), Math.max(margin, window.innerWidth - maxW - margin));
    const preferBelow = rect.bottom + 8 + 120 < window.innerHeight;
    const top = preferBelow ? rect.bottom + 8 : Math.max(margin, rect.top - 8);
    setTooltip({ title, meta, left, top });
  }, []);

  const hideTooltip = useCallback(() => {
    setTooltip(null);
  }, []);

  useEffect(() => {
    if (!tooltip) return;
    const onScroll = () => setTooltip(null);
    window.addEventListener('scroll', onScroll, true);
    return () => window.removeEventListener('scroll', onScroll, true);
  }, [tooltip]);

  return { tooltip, showTooltip, hideTooltip };
}
