import { useEffect, useRef, useState } from 'react';
import { ChatMessage } from './ChatMessage';
import { ChatInput } from './ChatInput';
import { MemoryPanel } from './MemoryPanel';
import { SearchPanel } from './SearchPanel';
import { useChatStore } from '../../store/chatStore';
import { useWorkspaceStore } from '../../store/workspaceStore';
import { deleteChatSession, getChatSessions, getPaper } from '../../api/client';
import type { ChatSession, PaperListItem } from '../../types';
import {
  ArrowRight,
  BookOpen,
  Brain,
  Filter,
  History,
  Library,
  Loader2,
  MessageCircle,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { PaperViewer } from '../library/PaperViewer';

const quickPrompts = [
  { icon: BookOpen, label: '全库方法综述', prompt: '请系统综述海冰浮冰尺寸分布（FSD）的主要提取方法与数值模式参数化路线，并用表格对比。' },
  { icon: Search, label: 'SAR 与光学对比', prompt: '对比 SAR（如 FloeD2-Net）与高分辨率光学影像在浮冰分割中的数据源条件与各自局限。' },
  { icon: Library, label: '幂律指数与尺度', prompt: '梳理不同观测研究中浮冰尺寸分布的幂律指数范围、拟合方法（MLE 与 LSF）及尺度截断差异。' },
  { icon: MessageCircle, label: '波浪破碎与模式', prompt: '边缘冰区（MIZ）海浪破碎与融化过程如何影响浮冰尺寸分布，数值模式中通常如何参数化？' },
];

interface ChatWindowProps {
  onNavigate?: (view: 'library' | 'chat' | 'writing') => void;
}

export function ChatWindow({ onNavigate }: ChatWindowProps) {
  const { workingPaperIds, setWorkingPapers, clearWorkingPapers, handoffToMatrix } = useWorkspaceStore();
  const {
    messages,
    isLoading,
    sendMessage,
    selectedPaperId,
    setSelectedPaper,
    scope,
    setScope,
    excludeIntro,
    setExcludeIntro,
    openSession,
    clearMessages,
    activeSessionId,
    activeSessionTitle,
  } = useChatStore();
  const bottomRef = useRef<HTMLDivElement>(null);
  const [showSearchPanel, setShowSearchPanel] = useState(false);
  const [showHistoryPanel, setShowHistoryPanel] = useState(false);
  const [showMemoryPanel, setShowMemoryPanel] = useState(false);
  const [historySessions, setHistorySessions] = useState<ChatSession[]>([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [viewerState, setViewerState] = useState<{ paper: PaperListItem; page: number; highlightText?: string; highlightChunkId?: string } | null>(null);

  useEffect(() => {
    const el = bottomRef.current;
    if (el) {
      const container = el.closest('.overflow-y-auto');
      if (container) container.scrollTop = container.scrollHeight;
    }
  }, [messages]);

  useEffect(() => {
    if (!showHistoryPanel) return;

    let cancelled = false;
    const timer = window.setTimeout(() => {
      setIsLoadingHistory(true);
      setHistoryError(null);
      getChatSessions({
        scope,
        paperId: scope === 'paper' ? selectedPaperId : null,
      })
        .then((sessions) => {
          if (!cancelled) setHistorySessions(sessions);
        })
        .catch((err) => {
          if (!cancelled) setHistoryError(err instanceof Error ? err.message : '加载历史对话失败');
        })
        .finally(() => {
          if (!cancelled) setIsLoadingHistory(false);
        });
    }, 0);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [showHistoryPanel, scope, selectedPaperId, activeSessionId]);

  const toggleHistoryPanel = () => {
    setShowHistoryPanel((prev) => !prev);
    setShowSearchPanel(false);
    setShowMemoryPanel(false);
  };

  const toggleSearchPanel = () => {
    setShowSearchPanel((prev) => !prev);
    setShowHistoryPanel(false);
    setShowMemoryPanel(false);
  };

  const toggleMemoryPanel = () => {
    setShowMemoryPanel((prev) => !prev);
    setShowHistoryPanel(false);
    setShowSearchPanel(false);
  };

  const openHistorySession = async (session: ChatSession) => {
    await openSession(session);
    setShowHistoryPanel(false);
  };

  const handleDeleteSession = async (sessionId: number) => {
    if (!window.confirm('确定删除这条对话记录吗？')) return;
    try {
      await deleteChatSession(sessionId);
      setHistorySessions((prev) => prev.filter((s) => s.id !== sessionId));
      if (sessionId === activeSessionId) {
        clearMessages();
      }
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : '删除对话失败');
    }
  };

  const handleOpenPdf = async (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => {
    try {
      const paper = await getPaper(paperId);
      setViewerState({ paper, page: pageNum, highlightText, highlightChunkId: chunkId });
    } catch (err) {
      console.error('打开 PDF 失败:', err);
    }
  };

  const historyTitle = scope === 'library'
    ? '全库历史会话'
    : selectedPaperId
      ? `论文 #${selectedPaperId} 历史会话`
      : '全部单篇会话';

  return (
    <div className="flex h-full flex-col">
      <header className="chat-header">
        <div className="chat-header-inner">
          <div className="scope-switcher">
            <button
              type="button"
              onClick={() => setScope('paper')}
              className={`scope-button ${scope === 'paper' ? 'scope-button-active' : ''}`}
            >
              <BookOpen size={14} />
              单篇
            </button>
            <button
              type="button"
              onClick={() => setScope('library')}
              className={`scope-button ${scope === 'library' ? 'scope-button-active' : ''}`}
            >
              <Library size={14} />
              全库
            </button>
          </div>

          {selectedPaperId && (
            <div className="flex h-[34px] items-center gap-1.5 rounded-full border border-[var(--color-border)] bg-[var(--surface)] px-3 text-xs text-[var(--color-ink-soft)]">
              <span className="font-bold text-[var(--color-ink)]">单篇 #{selectedPaperId}</span>
              <button
                type="button"
                onClick={() => setSelectedPaper(null)}
                className="rounded-full p-0.5 text-[var(--color-ink-mute)] hover:bg-[var(--color-primary-soft)] hover:text-[var(--color-ink)]"
                aria-label="清除当前单篇限定"
              >
                <X size={13} />
              </button>
            </div>
          )}

          <div className="ml-auto flex items-center gap-1.5">
            {activeSessionTitle && (
              <span className="hidden max-w-[180px] truncate text-xs font-semibold text-[var(--color-ink-mute)] lg:inline">
                {activeSessionTitle}
              </span>
            )}

            <button
              type="button"
              onClick={() => setExcludeIntro(!excludeIntro)}
              className={`flex h-[34px] items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition ${
                excludeIntro
                  ? 'border-[var(--fg)] bg-[var(--fg)] text-white'
                  : 'border-[var(--color-border)] bg-[var(--surface)] text-[var(--color-ink-soft)] hover:border-[var(--color-border-strong)]'
              }`}
              title="开启后检索将过滤各文献 Introduction 章节，避免误引引言二手转述"
            >
              <Filter size={12} />
              <span className="hidden sm:inline">排除引言转引</span>
            </button>

            {activeSessionId && (
              <button
                type="button"
                onClick={toggleMemoryPanel}
                className={`icon-button ${showMemoryPanel ? 'bg-[var(--color-primary-soft)] text-[var(--color-primary)]' : ''}`}
                aria-label={showMemoryPanel ? '关闭会话记忆' : '打开会话记忆'}
                title="跨会话研究记忆"
              >
                <Brain size={16} />
              </button>
            )}

            <button
              type="button"
              onClick={() => clearMessages()}
              className="icon-button"
              aria-label="新建对话"
              title="新建对话"
            >
              <Plus size={16} />
            </button>

            <button
              type="button"
              onClick={toggleHistoryPanel}
              className={`icon-button ${showHistoryPanel ? 'bg-[var(--color-primary-soft)] text-[var(--color-primary)]' : ''}`}
              aria-label={showHistoryPanel ? '关闭历史会话' : '打开历史会话'}
              title="历史会话"
            >
              <History size={16} />
            </button>

            <button
              type="button"
              onClick={toggleSearchPanel}
              className={`icon-button ${showSearchPanel ? 'bg-[var(--color-primary-soft)] text-[var(--color-primary)]' : ''}`}
              aria-label={showSearchPanel ? '关闭语义搜索栏' : '打开语义搜索栏'}
              title="语义检索原文片段"
            >
              {showSearchPanel ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
            </button>
          </div>
        </div>
      </header>

      <div className="min-h-0 flex flex-1">
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto px-7">
            <div className="mx-auto h-full max-w-5xl">
              {messages.length === 0 ? (
                <div className="empty-hero">
                  <div className="empty-hero-panel">
                    <div className="mx-auto mb-5 flex h-12 w-12 items-center justify-center rounded-[var(--radius-sm)] border border-[var(--glass-border-strong)] bg-[var(--surface)] text-[var(--color-ink)] shadow-sm">
                      <MessageCircle size={22} />
                    </div>
                    <p className="eyebrow">溯源问答</p>
                    <h2 className="mt-2 font-[var(--font-display)] text-[30px] font-bold leading-tight text-[var(--color-ink)]">
                      围绕文献库提问
                    </h2>
                    <p className="mx-auto mt-3 text-[14px] leading-6 text-[var(--color-ink-mute)] md:whitespace-nowrap">
                      支持中文跨语言检索本地全部文献，每条回答均附带原文片段与可点击直跳的 PDF 页码依据。
                    </p>

                    <div className="quick-chips">
                      {quickPrompts.map((item) => {
                        const Icon = item.icon;
                        return (
                          <button
                            key={item.label}
                            type="button"
                            onClick={() => sendMessage(item.prompt)}
                            className="quick-chip"
                          >
                            <Icon size={14} />
                            {item.label}
                            <ArrowRight size={12} />
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="py-6">
                  {messages.map((msg, idx) => {
                    const prevUserMsg = idx > 0 && messages[idx - 1]?.role === 'user' ? messages[idx - 1].content : undefined;
                    return (
                      <ChatMessage
                        key={msg.id}
                        message={msg}
                        queryText={prevUserMsg}
                        sessionId={activeSessionId}
                        onSelectPaper={setSelectedPaper}
                        onOpenPdf={handleOpenPdf}
                        onSendToMatrix={(ids) => {
                          handoffToMatrix(ids);
                          onNavigate?.('writing');
                        }}
                        onPinWorkingSet={(ids) => setWorkingPapers(ids)}
                      />
                    );
                  })}
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </div>

          {scope === 'library' && workingPaperIds.length > 0 && (
            <div className="mx-auto mb-1 flex w-full max-w-[820px] items-center justify-between gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-primary-soft)] px-3 py-1.5 text-xs text-[var(--color-ink-soft)]">
              <span>当前专题文献篮：已锁定 <strong>{workingPaperIds.length}</strong> 篇文献进行限定检索</span>
              <button
                type="button"
                onClick={clearWorkingPapers}
                className="font-semibold text-[var(--color-ink)] hover:underline"
              >
                清除限定
              </button>
            </div>
          )}

          <ChatInput onSend={sendMessage} isLoading={isLoading} />
        </div>

        {showHistoryPanel && (
          <aside className="flex w-80 shrink-0 flex-col border-l border-[var(--color-border)] bg-[var(--surface)]">
            <header className="flex items-center justify-between gap-3 border-b border-[var(--color-border)] px-4 py-3">
              <div className="min-w-0">
                <p className="eyebrow">历史记录</p>
                <h2 className="line-clamp-1 text-sm font-bold text-[var(--color-ink)]">{historyTitle}</h2>
              </div>
              <button
                type="button"
                onClick={() => setShowHistoryPanel(false)}
                className="icon-button h-8 w-8"
                aria-label="关闭历史会话"
              >
                <X size={15} />
              </button>
            </header>

            <div className="min-h-0 flex-1 overflow-y-auto p-3">
              {isLoadingHistory && (
                <div className="flex items-center justify-center gap-2 py-10 text-sm text-[var(--color-ink-mute)]">
                  <Loader2 size={17} className="animate-spin" />
                  加载历史会话中...
                </div>
              )}

              {!isLoadingHistory && historyError && (
                <div className="rounded-[var(--radius-sm)] border border-red-200 bg-red-50 px-3 py-4 text-sm font-semibold text-red-700">
                  {historyError}
                </div>
              )}

              {!isLoadingHistory && !historyError && historySessions.length === 0 && (
                <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] bg-[var(--color-primary-soft)] px-3 py-8 text-center text-sm text-[var(--color-ink-mute)]">
                  暂无历史会话。
                </div>
              )}

              {!isLoadingHistory && !historyError && historySessions.length > 0 && (
                <div className="space-y-2">
                  {historySessions.map((session) => {
                    const active = session.id === activeSessionId;
                    return (
                      <div
                        key={session.id}
                        className={`flex items-start gap-2 rounded-[var(--radius-sm)] border px-3 py-3 transition ${
                          active
                            ? 'border-[var(--color-border-strong)] bg-[var(--color-primary-soft)]'
                            : 'border-[var(--color-border)] bg-[var(--surface)] hover:border-[var(--color-border-strong)] hover:bg-[var(--color-primary-soft)]'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => void openHistorySession(session)}
                          className="min-w-0 flex-1 text-left"
                        >
                          <span className="line-clamp-2 text-sm font-bold text-[var(--color-ink)]">{session.title}</span>
                          <span className="mt-1 block text-xs text-[var(--color-ink-mute)]">
                            {session.scope === 'paper'
                              ? session.paperId
                                ? `单篇 #${session.paperId}`
                                : '未选定单篇'
                              : '全库范围'}
                          </span>
                          <span className="mt-1 block text-[11px] text-[var(--color-ink-mute)]">
                            {new Date(session.updatedAt).toLocaleString('zh-CN')}
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteSession(session.id)}
                          className="shrink-0 rounded p-1 text-[var(--color-ink-mute)] transition hover:bg-red-50 hover:text-red-600"
                          aria-label="删除对话"
                          title="删除对话"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </aside>
        )}

        {showSearchPanel && (
          <div className="w-80 shrink-0 border-l border-[var(--color-border)]">
            <SearchPanel onSelectPaper={setSelectedPaper} onOpenPdf={handleOpenPdf} />
          </div>
        )}

        {showMemoryPanel && activeSessionId && (
          <MemoryPanel sessionId={activeSessionId} onClose={() => setShowMemoryPanel(false)} />
        )}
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
