import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { BookOpen, Edit3, Eye, FileOutput } from 'lucide-react';
import type { ReferenceItem, WritingEvidence } from '../../types';
import { WritingEvidencePanel } from './WritingEvidencePanel';
import { ReferenceList } from './ReferenceList';
import { ExportPanel } from './ExportPanel';

type EditorSubTab = 'preview' | 'edit' | 'evidence' | 'export';

interface Props {
  outline: string;
  draft: string;
  evidence: WritingEvidence[];
  references: ReferenceItem[];
  exportMarkdown: string;
  exportLatex: string;
  isLoading: boolean;
  onOutlineChange: (value: string) => void;
  onDraftChange: (value: string) => void;
  onSyncExport: () => void;
  onOpenPdf?: (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => void;
}

function linkifyWritingCitations(md: string, validSet: Set<number>): string {
  if (validSet.size === 0) return md;
  return md.replace(/\[(\d+)\](?!\()/g, (full, numStr) => {
    const n = Number(numStr);
    if (validSet.has(n)) {
      return `[${n}](#wcite-${n})`;
    }
    return full;
  });
}

export function WritingEditor({
  outline,
  draft,
  evidence,
  references,
  exportMarkdown,
  exportLatex,
  isLoading,
  onOutlineChange,
  onDraftChange,
  onSyncExport,
  onOpenPdf,
}: Props) {
  const [subTab, setSubTab] = useState<EditorSubTab>('preview');
  const [showOutlineInPreview, setShowOutlineInPreview] = useState(false);

  const hasContent = Boolean(outline.trim() || draft.trim());
  const validIndexes = new Set(evidence.map((e) => e.index));

  const renderMarkdownBlock = (rawMd: string) => {
    const linked = linkifyWritingCitations(rawMd, validIndexes);
    return (
      <div className="markdown-content">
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
              if (href && href.startsWith('#wcite-')) {
                const idxNum = Number(href.slice(7));
                const hit = evidence.find((e) => e.index === idxNum);
                if (hit && onOpenPdf && hit.paperId > 0) {
                  const pg = hit.pageNum ?? hit.chunkIndex + 1;
                  return (
                    <button
                      type="button"
                      onClick={() => onOpenPdf(hit.paperId, pg, hit.content || hit.highlightProbe, hit.rawChunkId)}
                      className="cite-pill"
                      title={`定位原文：${hit.paperTitle}`}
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
          {linked}
        </ReactMarkdown>
      </div>
    );
  };

  return (
    <section className="surface writing-editor-shell">
      <div className="mb-4 shrink-0 border-b border-[var(--color-border)] pb-3.5">
        <div className="grid w-full grid-cols-2 gap-1 rounded-lg bg-[var(--color-bg-mute)] p-1 sm:grid-cols-4">
          <button
            type="button"
            onClick={() => setSubTab('preview')}
            className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              subTab === 'preview' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <Eye size={13} />
            草稿预览
          </button>
          <button
            type="button"
            onClick={() => setSubTab('edit')}
            className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              subTab === 'edit' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <Edit3 size={13} />
            编辑大纲与草稿
          </button>
          <button
            type="button"
            onClick={() => setSubTab('evidence')}
            className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              subTab === 'evidence' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <BookOpen size={13} />
            证据来源 ({evidence.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab('export')}
            className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              subTab === 'export' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <FileOutput size={13} />
            参考文献与导出 ({references.length})
          </button>
        </div>
      </div>

      <div className={`writing-editor-body ${subTab === 'edit' || subTab === 'export' ? 'writing-editor-body-edit' : ''}`}>
        {subTab === 'preview' && (
          <div>
            {!hasContent ? (
              <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] px-6 py-10 text-center">
                <p className="text-sm font-semibold text-[var(--color-ink)]">宽屏写作与溯源预览区</p>
                <p className="mx-auto mt-2 max-w-lg text-xs leading-6 text-[var(--color-ink-mute)]">
                  在左侧填写北极海冰/FSD 相关主题并点击「生成大纲」或「生成草稿」后，此处将渲染可点击{' '}
                  <span className="cite-pill">[n]</span> 直跳原 PDF 高亮的学术综述排版。
                </p>
              </div>
            ) : (
              <div className="space-y-5">
                {outline.trim() && (
                  <div className="rounded-lg border border-[var(--color-border)] bg-[var(--surface-warm)] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[var(--color-ink)]">综述大纲</span>
                      <button
                        type="button"
                        onClick={() => setShowOutlineInPreview((p) => !p)}
                        className="text-xs font-semibold text-[var(--color-ink-mute)] hover:text-[var(--color-ink)]"
                      >
                        {showOutlineInPreview || !draft.trim() ? '收起大纲' : '展开大纲'}
                      </button>
                    </div>
                    {(showOutlineInPreview || !draft.trim()) && (
                      <div className="mt-3 border-t border-[var(--color-border)] pt-3">
                        {renderMarkdownBlock(outline)}
                      </div>
                    )}
                  </div>
                )}

                {draft.trim() && (
                  <article className="draft-content-enter rounded-lg border border-[var(--color-border)] bg-[var(--surface)] p-6">
                    {renderMarkdownBlock(draft)}
                  </article>
                )}
              </div>
            )}
          </div>
        )}

        {subTab === 'edit' && (
          <div className="writing-edit-stack">
            <label className={`writing-edit-pane-outline ${outline.trim() ? 'draft-content-enter' : ''}`}>
              <span className="mb-1.5 block shrink-0 text-xs font-semibold text-[var(--color-ink-soft)]">大纲（支持 Markdown）</span>
              <textarea
                rows={6}
                value={outline}
                onChange={(event) => onOutlineChange(event.target.value)}
                placeholder="生成或手动输入综述大纲…"
                className="control writing-textarea writing-textarea-outline resize-none px-3.5 py-3 text-sm leading-6"
              />
            </label>

            <label className={`writing-edit-pane-draft ${draft.trim() ? 'draft-content-enter' : ''}`}>
              <span className="mb-1.5 block shrink-0 text-xs font-semibold text-[var(--color-ink-soft)]">草稿（编辑后可切回「草稿预览」检查排版与 [n] 引注）</span>
              <textarea
                rows={14}
                value={draft}
                onChange={(event) => onDraftChange(event.target.value)}
                placeholder="生成或手动输入综述草稿…"
                className="control writing-textarea writing-textarea-draft resize-none px-3.5 py-3 text-sm leading-7"
              />
            </label>
          </div>
        )}

        {subTab === 'evidence' && <WritingEvidencePanel evidence={evidence} onOpenPdf={onOpenPdf} columns={2} embedded />}

        {subTab === 'export' && (
          <div className="writing-export-stack">
            <div className="flex shrink-0 items-center justify-between gap-3">
              <p className="text-xs text-[var(--color-ink-mute)]">修改大纲或草稿后，点击右侧按钮刷新导出文本。</p>
              <button
                type="button"
                onClick={onSyncExport}
                disabled={isLoading || !draft.trim()}
                className="secondary-button min-h-[34px] px-3 py-1.5 text-xs"
              >
                同步刷新导出
              </button>
            </div>
            <ReferenceList references={references} className="writing-export-pane-refs" />
            <ExportPanel markdown={exportMarkdown} latex={exportLatex} className="writing-export-pane-export" />
          </div>
        )}
      </div>
    </section>
  );
}
