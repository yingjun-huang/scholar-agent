import type { ReferenceItem } from '../../types';

interface Props {
  references: ReferenceItem[];
  className?: string;
}

export function ReferenceList({ references, className = '' }: Props) {
  return (
    <section className={`surface ${className}`.trim()}>
      <div className="writing-section-header mb-2.5 flex shrink-0 items-center justify-between">
        <h2 className="text-sm font-bold text-[var(--color-ink)]">参考文献（{references.length}）</h2>
      </div>
      {references.length === 0 ? (
        <p className="text-sm text-[var(--color-ink-mute)]">生成后会自动列出参考文献。</p>
      ) : (
        <ol className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
          {references.map((reference) => (
            <li key={`${reference.index}-${reference.paperId}`} className="rounded-lg border border-[var(--color-border)] bg-[var(--surface)] p-2.5 text-xs leading-5 text-[var(--color-ink-soft)]">
              {reference.formatted}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
