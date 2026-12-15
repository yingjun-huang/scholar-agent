import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ExternalLink, Loader2, ShieldAlert, ShieldCheck, Sparkles } from 'lucide-react';
import { auditDraft, deepCheckAudit } from '../../api/client';
import type { AuditDeepCheckItem, AuditResponse } from '../../types';

interface Props {
  onOpenPdf: (paperId: number, pageNum: number, highlightText?: string, chunkId?: string) => void;
}

const SAMPLE_DRAFT =
  '高分辨率光学影像与 SAR 卫星影像常被用于北极海冰浮冰尺寸分布（FSD）提取。传统阈值与形态学分水岭算法易受融池与黏连浮冰影响导致过分割或欠分割，而双分支深度学习网络（如 FloeD2-Net）在边界保持上具有一定优势。部分数值模式通过幂律参数化刻画边缘冰区波浪破碎过程，但不同传感器的最小可分辨尺度和截断口径并不一致。';

const STATUS_META: Record<
  'supported_own' | 'secondary_cite_risk' | 'weak_evidence',
  { label: string; badgeClass: string; borderClass: string }
> = {
  supported_own: {
    label: '一手正文支撑',
    badgeClass: 'bg-green-50 text-green-700 ring-1 ring-green-200',
    borderClass: 'border-green-200',
  },
  secondary_cite_risk: {
    label: '疑似引言转引风险',
    badgeClass: 'bg-amber-50 text-amber-800 ring-1 ring-amber-200',
    borderClass: 'border-amber-200',
  },
  weak_evidence: {
    label: '证据偏弱 / 需核查',
    badgeClass: 'bg-red-50 text-red-700 ring-1 ring-red-200',
    borderClass: 'border-red-200',
  },
};

export function AuditTab({ onOpenPdf }: Props) {
  const [draftText, setDraftText] = useState('');
  const [excludeIntro, setExcludeIntro] = useState(false);
  const [result, setResult] = useState<AuditResponse | null>(null);
  const [deepResults, setDeepResults] = useState<Record<number, AuditDeepCheckItem>>({});
  const [deepLoading, setDeepLoading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAudit = async () => {
    const trimmed = draftText.trim();
    if (trimmed.length < 10) {
      setError('请粘贴至少 10 个字的论文草稿段落后再核查');
      return;
    }
    setLoading(true);
    setError(null);
    setDeepResults({});
    try {
      setResult(await auditDraft({ draftText: trimmed, excludeIntro }));
    } catch (err) {
      setError(err instanceof Error ? err.message : '核查失败');
    } finally {
      setLoading(false);
    }
  };

  const handleDeepCheck = async () => {
    if (!result || result.sentences.length === 0) return;
    setDeepLoading(true);
    setError(null);
    try {
      const res = await deepCheckAudit({ sentences: result.sentences });
      const mapped: Record<number, AuditDeepCheckItem> = {};
      for (const item of res.results) mapped[item.index] = item;
      setDeepResults(mapped);
    } catch (err) {
      setError(err instanceof Error ? err.message : '二阶 AI 深度核对失败');
    } finally {
      setDeepLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-[var(--color-ink)]">草稿逐句引用与转引核查</h2>
            <p className="mt-0.5 text-xs text-[var(--color-ink-mute)]">
              粘贴开题报告或论文段落，逐句核对本地文献库中的原文依据，并识别是否仅命中前人引言转引。
            </p>
          </div>
          <button
            type="button"
            onClick={() => setDraftText(SAMPLE_DRAFT)}
            className="secondary-button px-3 py-1.5 text-xs"
          >
            <Sparkles size={13} />
            填入示例段落
          </button>
        </div>

        <textarea
          value={draftText}
          onChange={(e) => setDraftText(e.target.value)}
          rows={5}
          placeholder="粘贴需要核查引用与原文依据的中文或英文研究段落..."
          className="control mt-4 h-auto min-h-32 w-full resize-y p-3 text-sm leading-6"
        />

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-[var(--color-ink-soft)]">
            <input
              type="checkbox"
              checked={excludeIntro}
              onChange={(e) => setExcludeIntro(e.target.checked)}
              className="accent-[var(--fg)]"
            />
            跳过引言综述（仅匹配各论文的方法 / 结果 / 结论一手正文）
          </label>

          <button
            type="button"
            onClick={() => void handleAudit()}
            disabled={loading || draftText.trim().length < 10}
            className="primary-button px-4 py-2 text-xs"
          >
            {loading ? <Loader2 size={14} className="animate-spin" /> : <ShieldCheck size={14} />}
            逐句核查依据
          </button>
        </div>
      </div>

      {error && (
        <div className="surface-solid p-4 text-sm font-semibold text-red-600">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-[var(--color-ink-mute)]">
              一阶本地检索已完成逐句定位；若段落含具体数值/百分比，可点击右侧按钮触发二阶 AI 事实与数值核对。
            </p>
            <button
              type="button"
              onClick={() => void handleDeepCheck()}
              disabled={deepLoading}
              className="secondary-button px-3.5 py-1.5 text-xs"
            >
              {deepLoading ? <Loader2 size={13} className="animate-spin" /> : <ShieldAlert size={13} />}
              {deepLoading ? 'AI 核对数值与结论中...' : '二阶 AI 深度核对数值与结论'}
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="surface flex items-center gap-3 p-4">
              <CheckCircle2 size={18} className="text-green-600" />
              <div>
                <p className="text-xs text-[var(--color-ink-mute)]">一手正文支撑</p>
                <p className="text-xl font-bold text-[var(--color-ink)]">{result.summary.supportedOwn} 句</p>
              </div>
            </div>
            <div className="surface flex items-center gap-3 p-4">
              <AlertTriangle size={18} className="text-amber-600" />
              <div>
                <p className="text-xs text-[var(--color-ink-mute)]">疑似引言转引风险</p>
                <p className="text-xl font-bold text-[var(--color-ink)]">{result.summary.secondaryCiteRisk} 句</p>
              </div>
            </div>
            <div className="surface flex items-center gap-3 p-4">
              <ShieldCheck size={18} className="text-[var(--color-ink-mute)]" />
              <div>
                <p className="text-xs text-[var(--color-ink-mute)]">证据偏弱 / 待补</p>
                <p className="text-xl font-bold text-[var(--color-ink)]">{result.summary.weakEvidence} 句</p>
              </div>
            </div>
          </div>

          <div className="space-y-3">
            {result.sentences.map((s) => {
              const meta = STATUS_META[s.status];
              const deep = deepResults[s.index];
              return (
                <article key={s.index} className={`surface border p-4 ${meta.borderClass}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold text-[var(--color-ink-mute)]">第 {s.index} 句</span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`pill text-[11px] ${meta.badgeClass}`}>{meta.label}</span>
                      {deep && (
                        <span
                          className={`pill text-[11px] ${
                            deep.factStatus === 'entailed'
                              ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                              : deep.factStatus === 'contradicted'
                                ? 'bg-rose-50 text-rose-700 ring-1 ring-rose-200'
                                : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                          }`}
                        >
                          {deep.factStatus === 'entailed'
                            ? 'AI核对：数值/结论一致'
                            : deep.factStatus === 'contradicted'
                              ? 'AI核对：存在数值/事实冲突'
                              : 'AI核对：原文未充分证实'}
                        </span>
                      )}
                    </div>
                  </div>
                  <p className="mt-2 text-sm font-medium leading-6 text-[var(--color-ink)]">{s.sentence}</p>
                  <p className="mt-1.5 text-xs text-[var(--color-ink-soft)]">{s.verdict}</p>
                  {deep?.factDetail && (
                    <p className="mt-1 rounded bg-[var(--color-primary-soft)] px-2.5 py-1 text-[11px] text-[var(--color-ink-soft)]">
                      二阶 NLI 核对说明：{deep.factDetail}
                    </p>
                  )}

                  {s.citations.length > 0 && (
                    <div className="mt-3 grid gap-2 sm:grid-cols-2">
                      {s.citations.slice(0, 2).map((c, idx) => (
                        <div key={`${c.paperId}-${idx}`} className="rounded-lg border border-[var(--color-border)] bg-[var(--color-primary-soft)] p-2.5 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-bold text-[var(--color-ink)]">{c.shortLabel}</span>
                            <span className="text-[11px] text-[var(--color-ink-mute)]">{c.sectionRole}</span>
                          </div>
                          <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-[var(--color-ink-soft)]">{c.text}</p>
                          {c.paperId > 0 && (
                            <button
                              type="button"
                              onClick={() => onOpenPdf(c.paperId, c.pageNum, c.text, c.rawChunkId)}
                              className="mt-1.5 inline-flex items-center gap-1 rounded border border-[var(--color-border-strong)] bg-[var(--surface)] px-2 py-0.5 text-[11px] font-semibold text-[var(--color-ink)] transition hover:bg-[var(--accent)] hover:text-[var(--accent-on)]"
                            >
                              <ExternalLink size={10} />
                              定位 {c.pageLabel}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </article>
              );
            })}
          </div>

          {result.recommendedExtraPapers.length > 0 && (
            <div className="surface p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-[var(--color-ink-mute)]">
                库内还可补充参考的关联文献
              </h3>
              <div className="mt-2.5 flex flex-wrap gap-2">
                {result.recommendedExtraPapers.map((p) => (
                  <button
                    key={p.paperId}
                    type="button"
                    onClick={() => p.paperId > 0 && onOpenPdf(p.paperId, p.pageNum ?? 1, p.text)}
                    className="quick-chip text-xs"
                  >
                    <span>{p.shortLabel} · {p.pageLabel}</span>
                    <ExternalLink size={11} />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
