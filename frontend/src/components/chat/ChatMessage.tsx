import { useState } from 'react';
import type { ChatMessage as ChatMessageType } from '../../types';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { ChevronDown, ChevronRight, Compass, FileDown, ThumbsDown, ThumbsUp } from 'lucide-react';
import { exportChatHtml, submitChatFeedback } from '../../api/client';
import { EvidenceList } from './EvidenceList';

interface Props {
  message: ChatMessageType;
  queryText?: string;
  sessionId?: number | null;
  onSelectPaper?: (paperId: number) => void;
  onOpenPdf?: (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => void;
  onSendToMatrix?: (paperIds: number[]) => void;
  onPinWorkingSet?: (paperIds: number[]) => void;
}

const BAD_CASE_TAGS = [
  '引用跳页不准',
  '漏掉关键文献',
  '误用二手转引',
  '回答截断或格式错',
  '编造未提及数据',
];

function linkifyCitations(md: string, validSet: Set<number>): string {
  if (validSet.size === 0) return md;
  return md.replace(/\[(\d+)\](?!\()/g, (full, numStr) => {
    const n = Number(numStr);
    if (validSet.has(n)) {
      return `[${n}](#cite-${n})`;
    }
    return full;
  });
}

export function ChatMessage({ message, queryText, sessionId, onSelectPaper, onOpenPdf, onSendToMatrix, onPinWorkingSet }: Props) {
  const isUser = message.role === 'user';
  const evidence = message.evidence ?? [];
  const steps = message.steps ?? [];
  const validCiteNums = new Set(evidence.map((item, idx) => item.citeIndex ?? idx + 1));
  const renderedContent = !isUser && message.content ? linkifyCitations(message.content, validCiteNums) : message.content;

  const [showSteps, setShowSteps] = useState(false);
  const [fbState, setFbState] = useState<'idle' | 'picking' | 'done'>('idle');
  const [fbRating, setFbRating] = useState<'up' | 'down' | null>(null);
  const [fbReason, setFbReason] = useState<string>('');
  const [exportingHtml, setExportingHtml] = useState(false);

  const handleExportHtml = async () => {
    if (!message.content || evidence.length === 0) return;
    setExportingHtml(true);
    try {
      const lm = message.trace?.latencyMs || {};
      const totalMs =
        typeof lm.total_ms === 'number'
          ? Math.round(lm.total_ms)
          : Math.round(Object.values(lm).reduce((acc, v) => acc + (typeof v === 'number' ? v : 0), 0));
      const htmlStr = await exportChatHtml({
        query: queryText || '学术文献研读问答',
        answer: message.content,
        evidence,
        latencyMs: totalMs,
        createdAt: new Date(message.timestamp).toLocaleString('zh-CN'),
      });
      const blob = new Blob([htmlStr], { type: 'text/html;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `scholar-brief-${Date.now()}.html`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error('导出科研简报失败:', err);
    } finally {
      setExportingHtml(false);
    }
  };

  const handleFeedback = async (rating: 'up' | 'down', reasonTag = '') => {
    setFbRating(rating);
    setFbReason(reasonTag);
    setFbState('done');
    try {
      await submitChatFeedback({
        sessionId: sessionId ?? null,
        messageId: message.id,
        rating,
        reasonTag,
      });
    } catch (err) {
      console.error('提交反馈失败:', err);
    }
  };

  return (
    <div className={`flex gap-3 py-3.5 ${isUser ? 'flex-row-reverse' : ''}`}>
      <div className={`avatar-chip ${isUser ? 'avatar-user' : 'avatar-assistant'}`}>
        {isUser ? '我' : 'AI'}
      </div>

      <div
        className={`message-bubble max-w-[85%] text-[var(--color-ink)] ${
          isUser ? 'message-bubble-user' : 'message-bubble-assistant'
        }`}
      >
        {!isUser && steps.length > 0 && (
          <div className="mb-3 rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] px-3 py-2 text-xs">
            <button
              type="button"
              onClick={() => setShowSteps((p) => !p)}
              className="flex w-full items-center justify-between gap-2 text-left font-semibold text-[var(--color-ink-soft)]"
            >
              <span className="inline-flex items-center gap-1.5">
                <Compass size={13} className={message.isStreaming ? 'animate-spin' : ''} />
                研读轨迹 · {steps[steps.length - 1]?.detail || steps[steps.length - 1]?.title || steps[steps.length - 1]?.label}
              </span>
              {showSteps || message.isStreaming ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            </button>
            {(showSteps || message.isStreaming) && (
              <div className="mt-2 space-y-1 border-t border-[var(--color-border)] pt-2 text-[11px] leading-5 text-[var(--color-ink-mute)]">
                {steps.map((st, idx) => (
                  <div key={`${st.stage}-${idx}`} className="flex items-start gap-2">
                    <span className="shrink-0 rounded bg-[var(--surface)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                      {idx + 1}. {st.title || st.label || st.stage}
                    </span>
                    <span className="text-[var(--color-ink-soft)]">{st.detail}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="markdown-content">
          {renderedContent ? (
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex]}
              components={{
                table: ({ children }) => (
                  <div className="md-table-wrap">
                    <table>{children}</table>
                  </div>
                ),
                a: ({ href, children }) => {
                  if (href && href.startsWith('#cite-')) {
                    const num = Number(href.slice(6));
                    const item = evidence.find((e, idx) => (e.citeIndex ?? idx + 1) === num);
                    if (item && onOpenPdf && item.paperId > 0) {
                      const pg = item.pageNum ?? item.chunkIndex + 1;
                      return (
                        <button
                          type="button"
                          onClick={() => onOpenPdf(item.paperId, pg, item.content || item.highlightProbe, item.rawChunkId)}
                          className="cite-pill"
                          title={`定位原文：${item.paperTitle}`}
                        >
                          [{children}]
                        </button>
                      );
                    }
                    return <span className="cite-pill">[{children}]</span>;
                  }
                  return (
                    <a href={href} target="_blank" rel="noreferrer" className="underline">
                      {children}
                    </a>
                  );
                },
              }}
            >
              {renderedContent}
            </ReactMarkdown>
          ) : message.isStreaming ? (
            <span className="inline-block animate-pulse text-[var(--color-ink-soft)]">生成中...</span>
          ) : (
            <span className="italic text-[var(--color-ink-mute)]">暂无内容</span>
          )}
        </div>

        {!isUser && !message.isStreaming && message.content && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] pt-2.5 text-[11px] text-[var(--color-ink-mute)]">
            {fbState === 'done' ? (
              <span className="font-medium text-[var(--color-ink-soft)]">
                {fbRating === 'up' ? '已点赞（有帮助）' : `已记录归因反馈：${fbReason}`}
              </span>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => void handleFeedback('up')}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-medium text-[var(--color-ink-soft)] transition hover:border-[var(--color-border-strong)] hover:text-[var(--color-ink)]"
                >
                  <ThumbsUp size={11} />
                  有帮助
                </button>
                <button
                  type="button"
                  onClick={() => setFbState((p) => (p === 'picking' ? 'idle' : 'picking'))}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-medium text-[var(--color-ink-soft)] transition hover:border-[var(--color-border-strong)] hover:text-[var(--color-ink)]"
                >
                  <ThumbsDown size={11} />
                  需改进
                </button>
                {fbState === 'picking' && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {BAD_CASE_TAGS.map((tag) => (
                      <button
                        key={tag}
                        type="button"
                        onClick={() => void handleFeedback('down', tag)}
                        className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 transition hover:bg-amber-100"
                      >
                        {tag}
                      </button>
                    ))}
                  </div>
                )}
              </>
            )}
            {evidence.length > 0 && (
              <button
                type="button"
                disabled={exportingHtml}
                onClick={() => void handleExportHtml()}
                className="ml-auto inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-medium text-[var(--color-ink-soft)] transition hover:border-[var(--color-border-strong)] hover:text-[var(--color-ink)] disabled:opacity-50"
                title="导出独立双栏 HTML 科研简报（离线可阅）"
              >
                <FileDown size={11} />
                {exportingHtml ? '导出中...' : '导出简报'}
              </button>
            )}
          </div>
        )}

        {!isUser && message.trace && (
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-[var(--color-ink-mute)]">
            {(() => {
              const lm = message.trace.latencyMs || {};
              const totalMs =
                typeof lm.total_ms === 'number'
                  ? lm.total_ms
                  : Object.values(lm).reduce((acc, v) => acc + (typeof v === 'number' ? v : 0), 0);
              return (
                <>
                  {message.trace.activeSkill && (
                    <span className="pill bg-[var(--surface)] text-[10px] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                      Skill {message.trace.activeSkill}
                    </span>
                  )}
                  {typeof message.trace.toolArtifactsCount === 'number' && message.trace.toolArtifactsCount > 0 && (
                    <span className="pill bg-[var(--surface)] text-[10px] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                      产物 {message.trace.toolArtifactsCount} 项
                    </span>
                  )}
                  <span className="pill bg-[var(--surface)] text-[10px] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                    耗时 {(totalMs / 1000).toFixed(2)}s
                  </span>
                  <span className="pill bg-[var(--surface)] text-[10px] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                    Cache {message.trace.cacheHitTokens ?? 0}/{message.trace.promptTokens ?? 0}
                  </span>
                  {message.trace.faithfulnessStatus && (
                    <span className="pill bg-[var(--surface)] text-[10px] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                      核查 {message.trace.faithfulnessStatus}
                    </span>
                  )}
                  <span className="pill bg-[var(--surface)] text-[10px] text-[var(--color-ink-soft)] ring-1 ring-[var(--color-border)]">
                    ¥{(message.trace.estimatedCostCny ?? 0).toFixed(4)}
                  </span>
                </>
              );
            })()}
          </div>
        )}

        {!isUser && (
          <EvidenceList
            evidence={message.evidence}
            onSelectPaper={onSelectPaper}
            onOpenPdf={onOpenPdf}
            onSendToMatrix={onSendToMatrix}
            onPinWorkingSet={onPinWorkingSet}
          />
        )}
      </div>
    </div>
  );
}
