import { useEffect, useState } from 'react';
import { exportWriting, generateDraft, generateOutline, getPaper, saveWritingVersion } from '../../api/client';
import { useWorkspaceStore } from '../../store/workspaceStore';
import type { CitationStyle, PaperListItem, ReferenceItem, WritingLength, WritingRequest, WritingResponse, WritingType } from '../../types';
import { Clock, FilePenLine, Save, ShieldCheck, Table } from 'lucide-react';
import { AuditTab } from './AuditTab';
import { MatrixTab } from './MatrixTab';
import { PaperPicker } from './PaperPicker';
import { PaperViewer } from '../library/PaperViewer';
import { VersionManager } from './VersionManager';
import { WritingConfigPanel } from './WritingConfigPanel';
import { WritingEditor } from './WritingEditor';

type WritingTab = 'draft' | 'matrix' | 'audit';

const emptyResponse: WritingResponse = {
  topic: '',
  outline: '',
  draft: '',
  references: [],
  evidence: [],
  exportMarkdown: '',
  exportLatex: '',
};

export function WritingPage() {
  const [activeTab, setActiveTab] = useState<WritingTab>('matrix');
  const pendingWritingTab = useWorkspaceStore((s) => s.pendingWritingTab);
  const consumePendingWritingTab = useWorkspaceStore((s) => s.consumePendingWritingTab);

  useEffect(() => {
    if (!pendingWritingTab) return;
    const timer = window.setTimeout(() => {
      const target = consumePendingWritingTab();
      if (target) setActiveTab(target);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [pendingWritingTab, consumePendingWritingTab]);
  const [topic, setTopic] = useState('');
  const [scope, setScope] = useState<'library' | 'selected'>('library');
  const [selectedPaperIds, setSelectedPaperIds] = useState<number[]>([]);
  const [writingType, setWritingType] = useState<WritingType>('literature-review');
  const [language, setLanguage] = useState<'zh' | 'en'>('zh');
  const [length, setLength] = useState<WritingLength>('standard');
  const [citationStyle, setCitationStyle] = useState<CitationStyle>('gbt7714');
  const [result, setResult] = useState<WritingResponse>(emptyResponse);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showVersions, setShowVersions] = useState(false);
  const [versionSaved, setVersionSaved] = useState(false);
  const [viewerState, setViewerState] = useState<{ paper: PaperListItem; page: number; highlightText?: string; highlightChunkId?: string } | null>(null);

  const buildRequest = (): WritingRequest => ({
    topic,
    scope,
    paperIds: scope === 'selected' ? selectedPaperIds : [],
    writingType,
    language,
    length,
    citationStyle,
    outline: result.outline,
    draft: result.draft,
    references: result.references.length > 0 ? result.references : undefined,
    evidence: result.evidence.length > 0 ? result.evidence : undefined,
  });

  const handleOpenPdf = async (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => {
    try {
      const paper = await getPaper(paperId);
      setViewerState({ paper, page: pageNum, highlightText, highlightChunkId: chunkId });
    } catch (err) {
      setError(err instanceof Error ? err.message : '打开原 PDF 失败');
    }
  };

  const run = async (action: 'outline' | 'draft' | 'export') => {
    setIsLoading(true);
    setError(null);
    try {
      const request = buildRequest();
      const response =
        action === 'outline'
          ? await generateOutline(request)
          : action === 'draft'
            ? await generateDraft(request)
            : await exportWriting(request);
      setResult(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成失败，请稍后重试。');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSaveVersion = async () => {
    if (!topic.trim() || !result.draft.trim()) return;
    setError(null);
    try {
      await saveWritingVersion({
        topic,
        outline: result.outline,
        draft: result.draft,
        references: result.references,
      });
      setVersionSaved(true);
      setTimeout(() => setVersionSaved(false), 2000);
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存版本失败');
    }
  };

  const handleLoadVersion = (data: { topic?: string; outline: string; draft: string; references: ReferenceItem[] }) => {
    if (data.topic) setTopic(data.topic);
    const refLines = data.references.map((r) => r.formatted).join('\n');
    const expMd = `# ${data.topic || topic || '文献综述'}\n\n${data.draft}${refLines ? `\n\n## 参考文献\n\n${refLines}` : ''}`;
    setResult((prev) => ({
      ...prev,
      topic: data.topic || prev.topic,
      outline: data.outline,
      draft: data.draft,
      references: data.references,
      exportMarkdown: expMd,
    }));
  };

  return (
    <div className="page-shell">
      <div className="page-content writing-page-content">
        <header className="page-header">
          <div>
            <p className="eyebrow">综述写作与核查</p>
            <h1 className="page-title">写作工作台</h1>
            <p className="page-subtitle">基于本地文献库进行综述写作、Table-1 横向对比抽表与草稿逐句引用核查。</p>
          </div>
          {activeTab === 'draft' && (
            <div className="writing-page-actions">
              <button
                type="button"
                onClick={() => void handleSaveVersion()}
                disabled={isLoading || !topic.trim() || !result.draft.trim()}
                className="secondary-button"
              >
                <Save size={16} />
                保存版本
              </button>
              <button
                type="button"
                onClick={() => setShowVersions(true)}
                className="secondary-button"
              >
                <Clock size={16} />
                版本历史
              </button>
            </div>
          )}
        </header>

        <div className="mb-5 flex w-fit gap-1.5 rounded-lg bg-[var(--color-bg-mute)] p-1">
          <button
            type="button"
            onClick={() => setActiveTab('matrix')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === 'matrix' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <Table size={14} />
            文献对比矩阵
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('audit')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === 'audit' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <ShieldCheck size={14} />
            草稿引用核查
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('draft')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === 'draft' ? 'bg-[var(--surface)] text-[var(--color-ink)] shadow-sm' : 'text-[var(--color-ink-mute)]'
            }`}
          >
            <FilePenLine size={14} />
            综述草稿
          </button>
        </div>

        {activeTab === 'draft' && (
          <>
            {error && (
              <div className="surface-solid mb-5 p-4 text-sm font-semibold text-red-600">
                {error}
              </div>
            )}
            {versionSaved && (
              <div className="surface-solid mb-5 p-4 text-sm font-semibold text-green-700">
                版本已保存。
              </div>
            )}

            <div className="writing-workspace-grid">
              <aside className="writing-config">
                <WritingConfigPanel
                  topic={topic}
                  writingType={writingType}
                  language={language}
                  length={length}
                  citationStyle={citationStyle}
                  isLoading={isLoading}
                  onTopicChange={setTopic}
                  onWritingTypeChange={setWritingType}
                  onLanguageChange={setLanguage}
                  onLengthChange={setLength}
                  onCitationStyleChange={setCitationStyle}
                  onGenerateOutline={() => void run('outline')}
                  onGenerateDraft={() => void run('draft')}
                />
                <PaperPicker
                  scope={scope}
                  selectedPaperIds={selectedPaperIds}
                  onScopeChange={setScope}
                  onSelectionChange={setSelectedPaperIds}
                />
              </aside>

              <main className="writing-editor">
                {isLoading && !result.outline && !result.draft ? (
                  <div className="surface writing-editor-shell p-5">
                    <div className="writing-editor-body">
                      <div className="skeleton skeleton-line-lg" style={{ height: 16, marginBottom: 20 }} />
                      <div className="skeleton" style={{ height: 160, borderRadius: 'var(--radius-sm)', marginBottom: 20 }} />
                      <div className="skeleton skeleton-line-md" style={{ height: 14, marginBottom: 16 }} />
                      <div className="skeleton" style={{ height: 360, borderRadius: 'var(--radius-sm)' }} />
                    </div>
                  </div>
                ) : (
                  <WritingEditor
                    outline={result.outline}
                    draft={result.draft}
                    evidence={result.evidence}
                    references={result.references}
                    exportMarkdown={result.exportMarkdown}
                    exportLatex={result.exportLatex}
                    isLoading={isLoading}
                    onOutlineChange={(outline) => setResult((prev) => ({ ...prev, outline }))}
                    onDraftChange={(draft) => setResult((prev) => ({ ...prev, draft }))}
                    onSyncExport={() => void run('export')}
                    onOpenPdf={handleOpenPdf}
                  />
                )}
              </main>
            </div>

            {showVersions && (
              <VersionManager
                topic={topic}
                outline={result.outline}
                draft={result.draft}
                references={result.references}
                onLoad={handleLoadVersion}
                onClose={() => setShowVersions(false)}
              />
            )}
          </>
        )}

        {activeTab === 'matrix' && <MatrixTab onOpenPdf={handleOpenPdf} />}

        {activeTab === 'audit' && <AuditTab onOpenPdf={handleOpenPdf} />}
      </div>

      {viewerState && (
        <PaperViewer
          paper={viewerState.paper}
          initialPage={viewerState.page}
          highlightText={viewerState.highlightText}
          highlightChunkId={viewerState.highlightChunkId}
          onClose={() => setViewerState(null)}
        />
      )}
    </div>
  );
}
