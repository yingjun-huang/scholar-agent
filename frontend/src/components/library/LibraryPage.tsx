import { useCallback, useEffect, useState } from 'react';
import { PaperCard } from './PaperCard';
import { PaperEditPanel } from './PaperEditPanel';
import { PaperImport } from './PaperImport';
import { PaperUpload } from './PaperUpload';
import { PaperViewer } from './PaperViewer';
import { StatsDashboard } from './StatsDashboard';
import { apiUrl } from '../../api/base';
import { deletePaper, getChatSessions, getPaper, getPaperStatus, getPapers, getSystemCapabilities, getSystemTraces, getTags, updatePaper } from '../../api/client';
import { useChatStore } from '../../store/chatStore';
import type { ChatSession, IngestJobEvent, PaperListItem, PaperSummary, PaperUpdateRequest, SystemCapabilities, SystemTracesResponse } from '../../types';
import type { View } from '../layout/Layout';
import { Activity, BarChart3, Filter, Loader2, Library, MessageCircle, Plus, RotateCcw, Search, X } from 'lucide-react';

interface Props {
  onNavigate: (view: View) => void;
}

export function LibraryPage({ onNavigate }: Props) {
  const [papers, setPapers] = useState<PaperListItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paperSaved, setPaperSaved] = useState(false);
  const [query, setQuery] = useState('');
  const [tag, setTag] = useState('');
  const [tags, setTags] = useState<string[]>([]);
  const [editingPaper, setEditingPaper] = useState<PaperSummary | null>(null);
  const [viewingPaper, setViewingPaper] = useState<PaperListItem | null>(null);
  const [chatPaper, setChatPaper] = useState<PaperListItem | null>(null);
  const [chatSessions, setChatSessions] = useState<ChatSession[]>([]);
  const [isLoadingSessions, setIsLoadingSessions] = useState(false);
  const [showStats, setShowStats] = useState(false);
  const [ingestJobs, setIngestJobs] = useState<Record<string, IngestJobEvent>>({});
  const [showDiagModal, setShowDiagModal] = useState(false);
  const [diagLoading, setDiagLoading] = useState(false);
  const [capabilities, setCapabilities] = useState<SystemCapabilities | null>(null);
  const [tracesData, setTracesData] = useState<SystemTracesResponse | null>(null);
  const openSession = useChatStore((state) => state.openSession);
  const createAndOpenSession = useChatStore((state) => state.createAndOpenSession);

  const handleOpenDiagnostics = async () => {
    setShowDiagModal(true);
    setDiagLoading(true);
    try {
      const [caps, tr] = await Promise.all([getSystemCapabilities(), getSystemTraces(15)]);
      setCapabilities(caps);
      setTracesData(tr);
    } catch (err) {
      console.error('加载系统诊断失败:', err);
    } finally {
      setDiagLoading(false);
    }
  };

  const loadPapers = useCallback(async (filters = { query, tag }) => {
    try {
      setIsLoading(true);
      setPapers(await getPapers({
        query: filters.query.trim() || undefined,
        tag: filters.tag || undefined,
      }));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载失败');
    } finally {
      setIsLoading(false);
    }
  }, [query, tag]);

  const loadTags = useCallback(async () => {
    try {
      setTags(await getTags());
    } catch (err) {
      console.error('加载标签失败:', err);
    }
  }, []);

  useEffect(() => {
    const es = new EventSource(apiUrl('/jobs/stream'));
    es.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as { category?: string; data?: IngestJobEvent };
        if (parsed?.category === 'ingest_job' && parsed.data?.job_id) {
          const job = parsed.data;
          setIngestJobs((prev) => ({ ...prev, [job.job_id]: job }));
          const normStatus = (job.status || '').toUpperCase();
          if (normStatus === 'READY' || normStatus === 'DONE' || normStatus === 'COMPLETED') {
            void loadPapers();
            void loadTags();
          }
        }
      } catch {
        // Ignore malformed SSE heartbeats
      }
    };
    return () => {
      es.close();
    };
  }, [loadPapers, loadTags]);

  useEffect(() => {
    window.setTimeout(() => {
      void loadPapers({ query: '', tag: '' });
      void loadTags();
    }, 0);
  }, [loadPapers, loadTags]);

  // Poll papers that are still processing (not READY / ERROR)
  useEffect(() => {
    const processingPapers = papers.filter(
      (p) => p.status !== 'READY' && p.status !== 'ERROR'
    );
    if (processingPapers.length === 0) return;

    const interval = window.setInterval(async () => {
      let changed = false;
      const updated = [...papers];
      for (const paper of processingPapers) {
        try {
          const { status } = await getPaperStatus(paper.id);
          const idx = updated.findIndex((p) => p.id === paper.id);
          if (idx >= 0 && updated[idx].status !== status) {
            updated[idx] = { ...updated[idx], status };
            changed = true;
          }
        } catch {
          // ignore individual failures during polling
        }
      }
      if (changed) {
        setPapers(updated);
        // If all papers are now terminal, reload fully
        if (updated.every((p) => p.status === 'READY' || p.status === 'ERROR')) {
          await loadPapers();
          await loadTags();
        }
      }
    }, 3000);

    return () => window.clearInterval(interval);
  }, [papers, loadPapers, loadTags]);

  const handleChat = async (paperId: number) => {
    const paper = papers.find((item) => item.id === paperId);
    if (!paper) return;
    setChatPaper(paper);
    setIsLoadingSessions(true);
    try {
      setChatSessions(await getChatSessions({ scope: 'paper', paperId }));
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载历史对话失败');
    } finally {
      setIsLoadingSessions(false);
    }
  };

  const enterSession = async (session: ChatSession) => {
    await openSession(session);
    setChatPaper(null);
    onNavigate('chat');
  };

  const createSession = async () => {
    if (!chatPaper) return;
    await createAndOpenSession({
      title: `${chatPaper.title} 对话`,
      scope: 'paper',
      paperId: chatPaper.id,
    });
    setChatPaper(null);
    onNavigate('chat');
  };

  const handleEdit = async (paperId: number) => {
    try {
      setEditingPaper(await getPaper(paperId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '打开编辑面板失败');
    }
  };

  const handleSave = async (payload: PaperUpdateRequest) => {
    if (!editingPaper) return;
    setIsSaving(true);
    setPaperSaved(false);
    try {
      await updatePaper(editingPaper.id, payload);
      setEditingPaper(null);
      setPaperSaved(true);
      setTimeout(() => setPaperSaved(false), 2000);
      await loadPapers();
      await loadTags();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async (paperId: number) => {
    if (!window.confirm('确定删除这篇论文吗？')) return;
    try {
      await deletePaper(paperId);
      await loadPapers();
      await loadTags();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
    }
  };

  const applyFilters = () => void loadPapers();

  const resetFilters = () => {
    setQuery('');
    setTag('');
    void loadPapers({ query: '', tag: '' });
  };

  const handleUploaded = (paper: PaperSummary) => {
    setPapers((prev) => [{
      id: paper.id,
      title: paper.title,
      authors: paper.authors,
      filename: paper.filename,
      status: paper.status,
      summary: paper.summary,
      tags: paper.tags,
      doi: paper.doi,
      sourceUrl: paper.sourceUrl,
      publishedAt: paper.publishedAt,
      createdAt: paper.createdAt,
    }, ...prev]);
    void loadTags();
  };

  return (
    <div className="page-shell">
      <div className="page-content">
        <header className="page-header">
          <div>
            <p className="eyebrow">本地文献库</p>
            <h1 className="page-title">文献库</h1>
            <p className="page-subtitle">共 {papers.length} 篇本地学术文献，支持在线上传、分类筛选与原页浏览。</p>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => void handleOpenDiagnostics()}
              className="icon-button"
              aria-label="系统诊断与 Trace"
              title="系统诊断与 Trace"
            >
              <Activity size={17} />
            </button>
            <button
              type="button"
              onClick={() => setShowStats((prev) => !prev)}
              className="icon-button"
              aria-label={showStats ? '隐藏统计' : '数据统计'}
              title={showStats ? '隐藏统计' : '数据统计'}
            >
              <BarChart3 size={17} />
            </button>
            <PaperImport onImported={handleUploaded} />
            <PaperUpload onUploaded={handleUploaded} />
          </div>
        </header>

        {Object.values(ingestJobs).length > 0 && (
          <div className="surface mb-4 space-y-2 p-3">
            <div className="flex items-center justify-between text-xs font-bold text-[var(--color-ink)]">
              <span>异步入库任务流（SSE）</span>
              <button
                type="button"
                onClick={() => setIngestJobs({})}
                className="text-[11px] font-normal text-[var(--color-ink-mute)] hover:text-[var(--color-ink)]"
              >
                清空列表
              </button>
            </div>
            {Object.values(ingestJobs).map((job) => (
              <div key={job.job_id} className="space-y-1 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-[var(--color-ink)]">{job.filename}</span>
                  <span className="shrink-0 text-[11px] text-[var(--color-ink-soft)]">
                    {job.stage} · {Math.round(job.progress)}%
                    {job.error ? ` (${job.error})` : ''}
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--color-border)]">
                  <div
                    className={`h-full transition-all ${['FAILED', 'ERROR'].includes((job.status || '').toUpperCase()) ? 'bg-red-500' : 'bg-[var(--accent)]'}`}
                    style={{ width: `${Math.min(100, Math.max(0, job.progress))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        {showStats && <StatsDashboard />}

        <div className="surface library-filter-bar mb-6 grid gap-3 p-3 lg:grid-cols-[1fr_180px_auto]">
          <label className="relative">
            <Search size={16} className="search-icon" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') applyFilters();
              }}
              placeholder="搜索标题、作者或摘要"
              className="control search-control text-sm"
            />
          </label>
          <select value={tag} onChange={(event) => setTag(event.target.value)} className="control px-3 text-sm">
            <option value="">全部标签</option>
            {(() => {
              const catOrder = ['遥感影像', '理论与数值模式', '学位论文', '用户上传'];
              const journalSet = new Set([
                'The Cryosphere',
                'GMD',
                'IEEE 遥感期刊',
                'JGR: Oceans',
                'GRL',
                'Earth & Space Science',
                'Elementa',
                'Remote Sensing',
                'Nature',
                'Scientific Reports',
                'Deep-Sea Research II',
                'Ocean Engineering',
                'JAG',
                'Polar Science',
                'Elsevier',
                'Phil. Trans. A',
                'Frontiers in Earth Science',
                'Annals of Applied Statistics',
              ]);
              const cats = catOrder.filter((c) => tags.includes(c));
              const journals = tags.filter((t) => journalSet.has(t));
              const custom = tags.filter((t) => !catOrder.includes(t) && !journalSet.has(t));
              return (
                <>
                  {cats.length > 0 && (
                    <optgroup label="研究分类">
                      {cats.map((item) => (
                        <option key={item} value={item}>{item}</option>
                      ))}
                    </optgroup>
                  )}
                  {journals.length > 0 && (
                    <optgroup label="主流期刊（≥2 篇）">
                      {journals.map((item) => (
                        <option key={item} value={item}>{item}</option>
                      ))}
                    </optgroup>
                  )}
                  {custom.length > 0 && (
                    <optgroup label="自定义标签">
                      {custom.map((item) => (
                        <option key={item} value={item}>{item}</option>
                      ))}
                    </optgroup>
                  )}
                </>
              );
            })()}
          </select>
          <div className="flex gap-2">
            <button type="button" onClick={applyFilters} className="primary-button">
              <Filter size={16} />
              筛选
            </button>
            <button type="button" onClick={resetFilters} className="icon-button h-[46px] w-[46px]" aria-label="重置筛选">
              <RotateCcw size={16} />
            </button>
          </div>
        </div>

        {isLoading && (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="skeleton-card">
                <div className="flex items-start justify-between gap-3 mb-4">
                  <div className="skeleton skeleton-avatar" />
                  <div className="skeleton" style={{ width: 52, height: 22, borderRadius: 999 }} />
                </div>
                <div className="skeleton skeleton-line skeleton-line-lg" style={{ height: 17 }} />
                <div className="skeleton skeleton-line skeleton-line-md" />
                <div className="skeleton skeleton-line skeleton-line-sm" style={{ marginBottom: 16 }} />
                <div className="skeleton skeleton-line skeleton-line-xl" />
                <div className="skeleton skeleton-line skeleton-line-lg" />
                <div className="skeleton skeleton-line skeleton-line-xl" style={{ width: '65%' }} />
                <div className="skeleton skeleton-line skeleton-line-md" style={{ width: '40%', marginBottom: 20 }} />
                <div className="paper-card-actions" style={{ marginTop: 'auto' }}>
                  <div className="skeleton skeleton-btn" />
                  <div className="skeleton skeleton-btn" />
                  <div className="skeleton skeleton-btn" />
                  <div className="skeleton skeleton-btn" />
                </div>
              </div>
            ))}
          </div>
        )}

        {error && (
          <div className="surface-solid py-12 text-center">
            <p className="text-sm font-semibold text-red-600">{error}</p>
            <button onClick={() => void loadPapers()} className="mt-3 text-sm font-bold text-[var(--color-ink)]">
              重试
            </button>
          </div>
        )}
        {paperSaved && (
          <div className="surface-solid mb-5 p-4 text-sm font-semibold text-green-700">
            论文信息已保存。
          </div>
        )}

        {!isLoading && !error && papers.length === 0 && (
          <div className="surface library-empty-state flex flex-col items-center gap-3 text-[var(--color-ink-mute)]">
            <Library size={48} strokeWidth={1.2} />
            <p className="font-bold text-[var(--color-ink)]">还没有符合条件的论文</p>
            <p className="text-sm">上传论文或调整筛选条件后再试。</p>
          </div>
        )}

        {!isLoading && papers.length > 0 && (
          <div className="grid library-grid sm:grid-cols-2 xl:grid-cols-3">
            {papers.map((paper) => (
              <PaperCard
                key={paper.id}
                paper={paper}
                onChat={handleChat}
                onEdit={handleEdit}
                onDelete={handleDelete}
                onView={setViewingPaper}
              />
            ))}
          </div>
        )}

        {editingPaper && (
          <PaperEditPanel
            paper={editingPaper}
            isSaving={isSaving}
            onClose={() => setEditingPaper(null)}
            onSave={handleSave}
          />
        )}

        {viewingPaper && (
          <PaperViewer paper={viewingPaper} onClose={() => setViewingPaper(null)} />
        )}

        {chatPaper && (
          <div className="fixed inset-0 z-50 flex items-center justify-center session-picker-backdrop bg-black/20 px-4 backdrop-blur-sm">
            <div className="surface-solid session-picker-dialog overflow-hidden rounded-[var(--radius-lg)] w-full max-w-xl p-5 shadow-[var(--shadow-lg)]">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="eyebrow">PAPER CHAT HISTORY</p>
                  <h2 className="mt-1 line-clamp-2 text-xl font-extrabold text-[var(--color-ink)]">{chatPaper.title}</h2>
                  <p className="mt-2 text-sm text-[var(--color-ink-mute)]">选择一个历史会话继续，或新建会话。</p>
                </div>
                <button
                  type="button"
                  onClick={() => setChatPaper(null)}
                  className="icon-button"
                  aria-label="关闭历史对话"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="mt-5 space-y-2">
                {isLoadingSessions && (
                  <div className="flex items-center justify-center gap-2 py-8 text-sm text-[var(--color-ink-mute)]">
                    <Loader2 size={18} className="animate-spin" />
                    加载历史对话...
                  </div>
                )}

                {!isLoadingSessions && chatSessions.length === 0 && (
                  <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] px-4 py-8 text-center text-sm text-[var(--color-ink-mute)]">
                    这篇论文还没有历史对话。
                  </div>
                )}

                {!isLoadingSessions && chatSessions.map((session) => (
                  <button
                    key={session.id}
                    type="button"
                    onClick={() => void enterSession(session)}
                    className="flex w-full items-center justify-between gap-3 rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--surface)] px-4 py-3 text-left transition hover:border-[var(--color-border-strong)] hover:bg-[var(--color-primary-soft)]"
                  >
                    <span>
                      <span className="block text-sm font-bold text-[var(--color-ink)]">{session.title}</span>
                      <span className="mt-1 block text-xs text-[var(--color-ink-mute)]">
                        最近更新 {new Date(session.updatedAt).toLocaleString('zh-CN')}
                      </span>
                    </span>
                    <MessageCircle size={17} className="text-[var(--color-ink)]" />
                  </button>
                ))}
              </div>

              <button type="button" onClick={() => void createSession()} className="primary-button mt-5 w-full">
                <Plus size={16} />
                新建会话
              </button>
            </div>
          </div>
        )}

        {showDiagModal && (
          <div className="modal-backdrop">
            <div className="modal-panel max-w-3xl max-h-[85vh] overflow-y-auto">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="eyebrow">SYSTEM CAPABILITIES & TRACES</p>
                  <h2 className="mt-1 text-xl font-extrabold text-[var(--color-ink)]">系统诊断与遥测 Trace</h2>
                </div>
                <button
                  type="button"
                  onClick={() => setShowDiagModal(false)}
                  className="icon-button"
                  aria-label="关闭系统诊断"
                >
                  <X size={16} />
                </button>
              </div>

              {diagLoading && (
                <div className="flex items-center justify-center gap-2 py-12 text-sm text-[var(--color-ink-mute)]">
                  <Loader2 size={18} className="animate-spin" /> 正在获取能力与 Trace 账本...
                </div>
              )}

              {!diagLoading && capabilities && (
                <div className="mt-4 space-y-4">
                  <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 text-xs">
                    <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-2.5">
                      <div className="text-[11px] text-[var(--color-ink-mute)]">底座 / LLM 模式</div>
                      <div className="mt-0.5 font-bold text-[var(--color-ink)]">
                        SQLite WAL · {capabilities.llmMode}
                      </div>
                    </div>
                    <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-2.5">
                      <div className="text-[11px] text-[var(--color-ink-mute)]">CUDA / 缓存</div>
                      <div className="mt-0.5 font-bold text-[var(--color-ink)]">
                        {(capabilities.cuda?.cuda_available ?? capabilities.cuda?.available) ? (capabilities.cuda.device_name || capabilities.cuda.device || 'GPU') : 'CPU'} · {capabilities.llmCacheEnabled ? 'Cache ON' : 'OFF'}
                      </div>
                    </div>
                    <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-2.5">
                      <div className="text-[11px] text-[var(--color-ink-mute)]">文献 / 父块 / 子块</div>
                      <div className="mt-0.5 font-bold text-[var(--color-ink)]">
                        {capabilities.storage.papers} / {capabilities.storage.parents} / {capabilities.storage.searchableChunks}
                      </div>
                    </div>
                    <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-2.5">
                      <div className="text-[11px] text-[var(--color-ink-mute)]">精确向量 / FTS5 / 引文</div>
                      <div className="mt-0.5 font-bold text-[var(--color-ink)]">
                        {capabilities.storage.vectorCount ?? capabilities.storage.qdrantVectors} / {capabilities.storage.ftsRows} / {capabilities.storage.citations}
                      </div>
                    </div>
                  </div>

                  {tracesData && (
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--color-ink-soft)]">
                        <span className="font-bold text-[var(--color-ink)]">
                          最近问答 Trace（共 {tracesData.summary.count} 条）
                        </span>
                        <span>
                          P50: {Math.round(tracesData.summary.p50_ms)}ms · P95: {Math.round(tracesData.summary.p95_ms)}ms · Cache命中率: {(tracesData.summary.cache_hit_rate * 100).toFixed(1)}% · 累计成本: ¥{tracesData.summary.total_cost_cny.toFixed(4)}
                        </span>
                      </div>
                      {tracesData.traces.length === 0 ? (
                        <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-4 text-center text-xs text-[var(--color-ink-mute)]">
                          暂无问答 Trace 记录。
                        </div>
                      ) : (
                        <div className="overflow-x-auto rounded-[var(--radius-sm)] border border-[var(--color-border)]">
                          <table className="w-full text-left text-xs">
                            <thead className="bg-[var(--color-primary-soft)] text-[var(--color-ink-soft)]">
                              <tr>
                                <th className="px-2.5 py-2">问题</th>
                                <th className="px-2.5 py-2">意图</th>
                                <th className="px-2.5 py-2">Tokens (Hit/In/Out)</th>
                                <th className="px-2.5 py-2">核查</th>
                                <th className="px-2.5 py-2">耗时</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[var(--color-border)]">
                              {tracesData.traces.map((t) => {
                                const totalMs = typeof t.latency_ms?.total_ms === 'number'
                                  ? t.latency_ms.total_ms
                                  : Object.values(t.latency_ms || {}).reduce((a, b) => a + (typeof b === 'number' ? b : 0), 0);
                                return (
                                  <tr key={t.trace_id}>
                                    <td className="max-w-[240px] truncate px-2.5 py-2 text-[var(--color-ink)]" title={t.query}>{t.query}</td>
                                    <td className="px-2.5 py-2 text-[var(--color-ink-soft)]">{t.intent}</td>
                                    <td className="px-2.5 py-2 text-[var(--color-ink-soft)]">{t.cache_hit_tokens}/{t.prompt_tokens}/{t.completion_tokens}</td>
                                    <td className="px-2.5 py-2 text-[var(--color-ink-soft)]">{t.faithfulness_status || '-'}</td>
                                    <td className="px-2.5 py-2 text-[var(--color-ink-soft)]">{(totalMs / 1000).toFixed(2)}s</td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
