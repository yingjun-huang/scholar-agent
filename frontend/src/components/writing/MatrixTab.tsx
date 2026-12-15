import { useEffect, useMemo, useState } from 'react';
import { Check, Copy, Download, ExternalLink, Loader2, Search, Table } from 'lucide-react';
import { generateMatrix, getPapers } from '../../api/client';
import { useWorkspaceStore } from '../../store/workspaceStore';
import type { MatrixResponse, PaperListItem } from '../../types';
import { PaperTitleTooltipPortal } from './PaperTitleTooltip';
import { usePaperTooltip } from './usePaperTooltip';

interface Props {
  onOpenPdf: (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => void;
}

export function MatrixTab({ onOpenPdf }: Props) {
  const { tooltip, showTooltip, hideTooltip } = usePaperTooltip();
  const [papers, setPapers] = useState<PaperListItem[]>([]);
  const [filterText, setFilterText] = useState('');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [matrix, setMatrix] = useState<MatrixResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        const list = await getPapers();
        setPapers(list);
        const preset = useWorkspaceStore.getState().consumeMatrixPreset();
        const workIds = useWorkspaceStore.getState().workingPaperIds;
        if (preset.length >= 2) {
          setSelectedIds(preset.slice(0, 12));
        } else if (workIds.length >= 2) {
          setSelectedIds(workIds.slice(0, 12));
        } else {
          const rsPreset = list.filter((p) => p.tags.includes('遥感影像')).slice(0, 4).map((p) => p.id);
          setSelectedIds(rsPreset.length >= 2 ? rsPreset : list.slice(0, 4).map((p) => p.id));
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : '加载文献列表失败');
      }
    })();
  }, []);

  const filteredPapers = useMemo(() => {
    const kw = filterText.trim().toLowerCase();
    if (!kw) return papers;
    return papers.filter((p) =>
      `${p.title} ${p.authors || ''} ${p.tags.join(' ')}`.toLowerCase().includes(kw)
    );
  }, [papers, filterText]);

  const togglePaper = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id)
        ? prev.filter((x) => x !== id)
        : prev.length >= 12
          ? prev
          : [...prev, id]
    );
  };

  const selectRsTop5 = () => {
    const rs = papers.filter((p) => p.tags.includes('遥感影像')).slice(0, 5).map((p) => p.id);
    setSelectedIds(rs.length >= 2 ? rs : papers.slice(0, 5).map((p) => p.id));
  };

  const handleGenerate = async () => {
    if (selectedIds.length < 2) {
      setError('请至少勾选 2 篇文献');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setMatrix(await generateMatrix({ paperIds: selectedIds }));
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成文献对比表失败');
    } finally {
      setLoading(false);
    }
  };

  const copyMarkdown = async () => {
    if (!matrix?.markdown) return;
    await navigator.clipboard.writeText(matrix.markdown);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const downloadCsv = () => {
    if (!matrix?.csvText) return;
    const blob = new Blob([`\uFEFF${matrix.csvText}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'ScholarAgent-文献对比表.csv';
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <div className="surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-[var(--color-ink)]">选择对比文献（{selectedIds.length} / 12）</h2>
            <p className="mt-0.5 text-xs text-[var(--color-ink-mute)]">
              本地混合检索定位原文 + 大模型结构化提炼「数据源、核心方法、统计口径、验证与局限」四维对比表，页码直跳原页高亮。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={selectRsTop5} className="secondary-button px-3 py-1.5 text-xs">
              选前 5 篇遥感影像
            </button>
            <button
              type="button"
              onClick={() => void handleGenerate()}
              disabled={loading || selectedIds.length < 2}
              className="primary-button px-4 py-2 text-xs"
            >
              {loading ? <Loader2 size={14} className="animate-spin" /> : <Table size={14} />}
              {loading ? '正在检索并提炼文献对比表...' : '一键抽取文献对比表'}
            </button>
          </div>
        </div>

        <label className="relative mt-4 block max-w-md">
          <Search size={15} className="search-icon" />
          <input
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="按标题、作者或期刊筛选..."
            className="control search-control text-sm"
          />
        </label>

        <div className="mt-3 grid max-h-[340px] gap-2 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-3">
          {filteredPapers.map((p) => {
            const checked = selectedIds.includes(p.id);
            const metaText = `${p.authors || '未知作者'}${p.publishedAt ? ` · ${p.publishedAt}` : ''}`;
            return (
              <label
                key={p.id}
                title={p.title}
                onMouseEnter={(e) => showTooltip(e.currentTarget, p.title, metaText)}
                onMouseLeave={hideTooltip}
                className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-2.5 text-xs transition ${
                  checked
                    ? 'border-[var(--color-border-strong)] bg-[var(--color-primary-soft)]'
                    : 'border-[var(--color-border)] bg-[var(--surface)] hover:border-[var(--color-border-strong)]'
                }`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => togglePaper(p.id)}
                  className="mt-0.5 accent-[var(--fg)]"
                />
                <span className="min-w-0">
                  <span className="line-clamp-2 font-semibold text-[var(--color-ink)]">{p.title}</span>
                  <span className="mt-0.5 block truncate text-[11px] text-[var(--color-ink-mute)]">
                    {metaText}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </div>

      {error && (
        <div className="surface-solid p-4 text-sm font-semibold text-red-600">
          {error}
        </div>
      )}

      {matrix && (
        <div className="surface p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-[var(--color-ink)]">
                横向对比矩阵（已抽取 {matrix.rows.length} 篇文献）
              </h3>
              <p className="text-xs text-[var(--color-ink-mute)]">点击任意单元格中的页码按钮，可直接打开原 PDF 核验上下文。</p>
            </div>
            <div className="flex gap-2">
              <button type="button" onClick={() => void copyMarkdown()} className="secondary-button px-3 py-1.5 text-xs">
                {copied ? <Check size={13} /> : <Copy size={13} />}
                {copied ? '已复制 Markdown' : '复制 Markdown 表格'}
              </button>
              <button type="button" onClick={downloadCsv} className="secondary-button px-3 py-1.5 text-xs">
                <Download size={13} />
                导出 CSV
              </button>
            </div>
          </div>

          <div className="overflow-x-auto rounded-lg border border-[var(--color-border)]">
            <table className="w-full min-w-[820px] border-collapse text-left text-xs">
              <thead className="bg-[var(--color-primary-soft)] text-[var(--color-ink)]">
                <tr>
                  <th className="border-b border-[var(--color-border)] px-3 py-2.5 font-bold">文献 / 期刊</th>
                  {matrix.columns.map((col) => (
                    <th key={col.key} className="border-b border-[var(--color-border)] px-3 py-2.5 font-bold">
                      {col.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {matrix.rows.map((row) => (
                  <tr key={row.docId} className="border-b border-[var(--color-border)] align-top last:border-b-0">
                    <td
                      className="w-52 bg-[var(--surface)] px-3 py-3"
                      title={row.title}
                      onMouseEnter={(e) => showTooltip(e.currentTarget, row.title, `${row.shortLabel} · ${row.journal} · ${row.categoryLabel}`)}
                      onMouseLeave={hideTooltip}
                    >
                      <p className="font-bold text-[var(--color-ink)]">{row.shortLabel}</p>
                      <p className="mt-1 text-[11px] text-[var(--color-ink-mute)]">
                        {row.journal} · {row.categoryLabel}
                      </p>
                    </td>
                    {matrix.columns.map((col) => {
                      const cell = row.cells[col.key];
                      const cit = cell?.citation;
                      return (
                        <td key={col.key} className="px-3 py-3 leading-5 text-[var(--color-ink-soft)]">
                          <p>{cell?.summary || '当前切片未命中相关表述'}</p>
                          {cit && cit.paperId > 0 && (
                            <button
                              type="button"
                              onClick={() => onOpenPdf(cit.paperId, cit.pageNum, cit.text || cit.highlightProbe, cit.rawChunkId)}
                              className="mt-2 inline-flex items-center gap-1 rounded border border-[var(--color-border-strong)] bg-[var(--color-primary-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--color-ink)] transition hover:bg-[var(--accent)] hover:text-[var(--accent-on)]"
                            >
                              <ExternalLink size={10} />
                              {cit.pageLabel}
                            </button>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <PaperTitleTooltipPortal tooltip={tooltip} />
    </div>
  );
}
