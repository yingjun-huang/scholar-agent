import type { WritingEvidence } from '../../types';
import { ExternalLink } from 'lucide-react';

interface Props {
  evidence: WritingEvidence[];
  onOpenPdf?: (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => void;
  columns?: 1 | 2;
  embedded?: boolean;
}

export function WritingEvidencePanel({ evidence, onOpenPdf, columns = 1, embedded = false }: Props) {
  return (
    <section className={embedded ? 'space-y-3' : columns === 1 ? 'space-y-3' : 'surface'}>
      {columns === 2 && (
        <div className="mb-4">
          <h2 className="text-sm font-bold text-[var(--color-ink)]">证据来源</h2>
          <p className="mt-1 text-xs leading-5 text-[var(--color-ink-mute)]">
            草稿中的来源编号对应这些本地文献片段，点击可直接核对 PDF 原页并高亮定位。
          </p>
        </div>
      )}

      {evidence.length === 0 ? (
        <p className="writing-empty-state rounded-lg border border-[var(--color-border)] p-4 text-sm leading-6 text-[var(--color-ink-mute)]">
          生成大纲或草稿后，这里会显示可跳转原页的证据片段。
        </p>
      ) : (
        <div className={columns === 2 ? 'grid gap-3 md:grid-cols-2' : 'space-y-3'}>
          {evidence.map((item) => {
            const pageNum = item.pageNum ?? item.chunkIndex + 1;
            const isIntro = item.section === 'Introduction' || item.sectionRole === '引言/前人综述';
            return (
              <article key={item.chunkId} className="rounded-lg border border-[var(--color-border)] bg-[var(--surface)] p-3.5">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <span className="pill bg-[var(--accent)] text-[var(--accent-on)] text-[10px]">[{item.index}]</span>
                    {item.sectionRole && (
                      <span
                        className={`pill text-[10px] ${
                          isIntro
                            ? 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                            : 'bg-[var(--surface)] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]'
                        }`}
                      >
                        {item.sectionRole}
                      </span>
                    )}
                  </div>
                  <span className="text-xs text-[var(--color-ink-mute)]">{Math.round(item.similarity * 100)}%</span>
                </div>
                <h3 className="line-clamp-2 text-sm font-semibold leading-5 text-[var(--color-ink)]">{item.paperTitle}</h3>
                <p className="mt-1 text-xs text-[var(--color-ink-mute)]">PDF 第 {pageNum} 页</p>
                <p className="mt-2 line-clamp-4 text-xs leading-5 text-[var(--color-ink-soft)]">{item.content}</p>
                {onOpenPdf && item.paperId > 0 && (
                  <button
                    type="button"
                    onClick={() => onOpenPdf(item.paperId, pageNum, item.content || item.highlightProbe, item.rawChunkId)}
                    className="mt-2.5 inline-flex items-center gap-1 rounded-md border border-[var(--color-border-strong)] bg-[var(--color-primary-soft)] px-2 py-1 text-[11px] font-semibold text-[var(--color-ink)] transition hover:bg-[var(--accent)] hover:text-[var(--accent-on)]"
                  >
                    <ExternalLink size={11} />
                    定位原段（第 {pageNum} 页）
                  </button>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
