import { useState } from 'react';
import type { EvidenceChunk } from '../../types';
import { BookOpen, BookmarkCheck, ChevronDown, ChevronUp, ExternalLink, Percent, Table } from 'lucide-react';

interface Props {
  evidence?: EvidenceChunk[];
  onSelectPaper?: (paperId: number) => void;
  onOpenPdf?: (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => void;
  onSendToMatrix?: (paperIds: number[]) => void;
  onPinWorkingSet?: (paperIds: number[]) => void;
}

export function EvidenceList({ evidence, onSelectPaper, onOpenPdf, onSendToMatrix, onPinWorkingSet }: Props) {
  const [expanded, setExpanded] = useState(false);
  const [pinnedMsg, setPinnedMsg] = useState(false);
  if (!evidence || evidence.length === 0) return null;

  const uniquePaperIds = Array.from(
    new Set(evidence.map((e) => e.paperId).filter((id) => Number.isFinite(id) && id > 0))
  );

  const limit = 6;
  const visible = expanded || evidence.length <= limit ? evidence : evidence.slice(0, limit);

  return (
    <div className="mt-4 space-y-2 border-t border-[var(--color-border)] pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-[var(--color-ink-mute)]">
        <span className="flex items-center gap-2">
          <BookOpen size={14} />
          来源证据（共 {evidence.length} 条 · 覆盖 {uniquePaperIds.length} 篇文献 · 点击正文 [编号] 定位原文）
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          {uniquePaperIds.length >= 2 && onSendToMatrix && (
            <button
              type="button"
              onClick={() => onSendToMatrix(uniquePaperIds)}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-semibold text-[var(--color-ink)] transition hover:bg-[var(--accent)] hover:text-[var(--accent-on)]"
            >
              <Table size={11} />
              转为对比矩阵（{Math.min(12, uniquePaperIds.length)} 篇）
            </button>
          )}
          {uniquePaperIds.length >= 2 && onPinWorkingSet && (
            <button
              type="button"
              onClick={() => {
                onPinWorkingSet(uniquePaperIds);
                setPinnedMsg(true);
                setTimeout(() => setPinnedMsg(false), 1800);
              }}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-semibold text-[var(--color-ink-soft)] transition hover:border-[var(--color-border-strong)] hover:text-[var(--color-ink)]"
            >
              <BookmarkCheck size={11} />
              {pinnedMsg ? '已固定为专题池' : '设为专题池'}
            </button>
          )}
          {evidence.length > limit && (
            <button
              type="button"
              onClick={() => setExpanded((p) => !p)}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-semibold text-[var(--color-ink)] hover:border-[var(--color-border-strong)]"
            >
              {expanded ? (
                <>
                  <ChevronUp size={12} /> 收起
                </>
              ) : (
                <>
                  <ChevronDown size={12} /> 展开全部 {evidence.length} 条
                </>
              )}
            </button>
          )}
        </div>
      </div>
      <div className="grid gap-2">
        {visible.map((item, idx) => {
          const pageNum = item.pageNum ?? item.chunkIndex + 1;
          const isIntro = item.section === 'Introduction' || item.sectionRole === '引言/前人综述';
          return (
            <div
              key={`${item.chunkId}-${idx}`}
              className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-3 text-left transition hover:border-[var(--color-border-strong)] hover:bg-[var(--surface)]"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-center gap-1.5">
                  <span className="pill shrink-0 bg-[var(--accent)] text-[var(--accent-on)] text-[10px]">
                    [{item.citeIndex ?? idx + 1}]
                  </span>
                  <span className="line-clamp-1 text-xs font-bold text-[var(--color-ink)]">
                    {item.paperTitle}
                  </span>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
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
                  <span className="inline-flex items-center gap-0.5 text-xs text-[var(--color-ink-mute)]">
                    <Percent size={11} />
                    {(item.similarity * 100).toFixed(0)}
                  </span>
                </div>
              </div>
              <p className="mt-1.5 line-clamp-3 text-xs leading-5 text-[var(--color-ink-soft)]">
                {item.content}
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {onOpenPdf && item.paperId > 0 && (
                  <button
                    type="button"
                    onClick={() => onOpenPdf(item.paperId, pageNum, item.content || item.highlightProbe, item.rawChunkId)}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border-strong)] bg-[var(--surface)] px-2 py-1 text-[11px] font-semibold text-[var(--color-ink)] transition hover:bg-[var(--accent)] hover:text-[var(--accent-on)]"
                  >
                    <ExternalLink size={11} />
                    定位原段（PDF 第 {pageNum} 页）
                  </button>
                )}
                {onSelectPaper && item.paperId > 0 && (
                  <button
                    type="button"
                    onClick={() => onSelectPaper(item.paperId)}
                    className="text-[11px] font-semibold text-[var(--color-ink-mute)] hover:text-[var(--color-ink)] hover:underline"
                  >
                    仅围绕该篇追问
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
