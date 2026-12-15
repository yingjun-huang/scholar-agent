"""LLM abstraction: ¥0 OfflineStructuredSynthesizer + DeepSeek OpenAI-compatible streaming client."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import AsyncIterator

import httpx

from scholar_rag.retrieval import RetrievalHit


@dataclass
class LLMUsageStats:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0


_SENSOR_PATTERNS = [
    ("SAR / Sentinel-1", re.compile(r"\b(?:SAR|Sentinel-1|RADARSAT|polarimetric|极化\s*SAR)\b", re.IGNORECASE)),
    ("高分辨率光学卫星", re.compile(r"\b(?:WorldView|QuickBird|MODIS|optical satellite|Landsat|高分辨率.*影像)\b", re.IGNORECASE)),
    ("近景 / 机载 / 无人机光学", re.compile(r"\b(?:close-range|aerial|drone|UAV|shipborne|photograph)\b", re.IGNORECASE)),
    ("耦合数值模式 / 卫星测高", re.compile(r"\b(?:neXtSIM|CICE|coupled|prognostic|numerical model|altimetry|WIFF)\b", re.IGNORECASE)),
]

_METRIC_PATTERNS = [
    ("mIoU / IoU", re.compile(r"\b(?:mIoU|IoU)\b", re.IGNORECASE)),
    ("F1 / Precision / Recall", re.compile(r"\b(?:F1|F-score|precision|recall)\b", re.IGNORECASE)),
    ("OA / Kappa", re.compile(r"\b(?:overall accuracy|\bOA\b|Kappa)\b", re.IGNORECASE)),
    ("幂律指数 / FSD 分布参数", re.compile(r"\b(?:power[- ]law|exponent|caliper|perimeter density|FSD)\b", re.IGNORECASE)),
]


def infer_paper_experimental_profile(hits: list[RetrievalHit]) -> dict[str, dict[str, str]]:
    """Extract grounded sensor / metric hints per document directly from retrieved text."""
    by_doc: dict[str, list[RetrievalHit]] = {}
    for h in hits:
        by_doc.setdefault(h.doc_id, []).append(h)

    profiles: dict[str, dict[str, str]] = {}
    for doc_id, doc_hits in by_doc.items():
        combined = " ".join([doc_hits[0].title] + [h.text for h in doc_hits])
        sensors = [label for label, pat in _SENSOR_PATTERNS if pat.search(combined)]
        metrics = [label for label, pat in _METRIC_PATTERNS if pat.search(combined)]
        profiles[doc_id] = {
            "short_label": doc_hits[0].short_label,
            "sensor": " / ".join(sensors[:2]) if sensors else "未明确提及（请核对原页）",
            "metric": " / ".join(metrics[:2]) if metrics else "未明确提及（请核对原页）",
            "category_label": doc_hits[0].category_label,
        }
    return profiles


def evaluate_comparability(profiles: dict[str, dict[str, str]]) -> dict[str, object]:
    """Enforce P0 Comparability Guardrail: forbid ranking when sensors or metrics differ."""
    if len(profiles) < 2:
        return {"comparable": True, "reason": "", "distinct_sensors": [], "distinct_metrics": []}

    sensors = sorted({p["sensor"] for p in profiles.values()})
    metrics = sorted({p["metric"] for p in profiles.values()})
    unknown_present = any("未明确提及" in s for s in sensors) or any("未明确提及" in m for m in metrics)

    reasons: list[str] = []
    if len(sensors) > 1:
        reasons.append(f"传感器/数据源口径不一致（{'; '.join(sensors)}）")
    if len(metrics) > 1:
        reasons.append(f"评价指标口径不一致（{'; '.join(metrics)}）")
    if unknown_present:
        reasons.append("部分论文在当前检索片段中未完整披露传感器或评价指标口径")

    if reasons:
        return {
            "comparable": False,
            "ban_ranking": True,
            "reason": "；".join(reasons) + "。按领域可比性红线规则，以下对比表仅作客观条件并列展示，**禁止跨论文直接性能排名**。",
            "distinct_sensors": sensors,
            "distinct_metrics": metrics,
        }
    return {
        "comparable": True,
        "ban_ranking": False,
        "reason": "命中片段显示文献传感器与主要评价口径一致，仍建议点击引用核对样本分辨率与数据集划分。",
        "distinct_sensors": sensors,
        "distinct_metrics": metrics,
    }


class OfflineStructuredSynthesizer:
    """Deterministic zero-API synthesizer that renders grounded answers & Comparability Guardrail tables."""

    def _compact_snippet(self, text: str, max_len: int = 165) -> str:
        clean = re.sub(r"\s+", " ", text).strip()
        # Prevent paper-internal IEEE references like [50] or [12, 13] from colliding with ScholarRAG [n] badges
        clean = re.sub(r"\[(\d+(?:\s*[,–\-]\s*\d+)*)\]", r"(\1)", clean)
        if len(clean) <= max_len:
            return clean
        return clean[:max_len].rstrip() + "…"

    def synthesize(
        self,
        *,
        query: str,
        state: str,
        hits: list[RetrievalHit],
        comparability: dict[str, object],
    ) -> str:
        if state == "COMPARE":
            by_doc: dict[str, list[RetrievalHit]] = {}
            for h in hits:
                by_doc.setdefault(h.doc_id, []).append(h)

            profiles = infer_paper_experimental_profile(hits)
            lines = [
                f"### 多文献横向对比（离线证据汇总模式 · 共命中 {len(by_doc)} 篇独立文献）",
                "",
            ]
            if not comparability.get("comparable", True):
                lines.append(f"> ⚠️ **可比性校验提示**：{comparability.get('reason')}")
                lines.append("")

            lines.extend(
                [
                    "| 文献 | 分类 | 传感器 / 数据源 | 评价指标口径 | 检索原文核心片段（点击下方引用核对 PDF 原页） |",
                    "| :--- | :--- | :--- | :--- | :--- |",
                ]
            )
            hit_to_num = {h.chunk_id: idx + 1 for idx, h in enumerate(hits)}
            for doc_id, doc_hits in by_doc.items():
                prof = profiles[doc_id]
                cites = "".join(f"[{hit_to_num[h.chunk_id]}]" for h in doc_hits)
                snippet = self._compact_snippet(doc_hits[0].text, 130).replace("|", "\\|")
                lines.append(
                    f"| **{prof['short_label']}** {cites} | {prof['category_label']} | {prof['sensor']} | {prof['metric']} | {snippet} |"
                )

            lines.extend(
                [
                    "",
                    "### 关键条件差异与核验建议",
                ]
            )
            for idx, h in enumerate(hits, start=1):
                pg_lbl = f"PDF 第 {h.page_start} 页" if h.page_start == h.page_end else f"PDF 第 {h.page_start}–{h.page_end} 页"
                sec = f" · §{h.section}" if h.section else ""
                lines.append(
                    f"- **[{idx}] {h.short_label}（{pg_lbl}{sec}）**：{self._compact_snippet(h.text, 180)}"
                )
            lines.append(
                "\n*注：当前运行在 **¥0 离线演示模式**（已完成本地 `bge-m3` 跨语言检索与 `bge-reranker-base` 精排），接入 DeepSeek API 后将自动切换为自然语言深度综述与参数归纳。*"
            )
            return "\n".join(lines)

        # SINGLE_QA or INSUFFICIENT_COMPARE
        lines = []
        if state == "INSUFFICIENT_COMPARE":
            lines.append(
                "> ℹ️ **对比降级提示**：当前检索范围内仅有 **1 篇** 文献达到相关性阈值；为防止强行凑表产生幻觉，已自动转为单篇深度溯源解答。"
            )
            lines.append("")

        lines.append(f"### 检索证据精要（离线证据汇总模式 · 问题：`{query}`）")
        lines.append("")
        for idx, h in enumerate(hits, start=1):
            sec = f" · §{h.section}" if h.section else ""
            pg_lbl = f"PDF 第 {h.page_start} 页" if h.page_start == h.page_end else f"PDF 第 {h.page_start}–{h.page_end} 页"
            lines.append(
                f"{idx}. **{h.short_label}**（{pg_lbl}{sec} · 综合相关度 `{h.final_score:.2f}`）[{idx}]  \n"
                f"   {self._compact_snippet(h.text, 220)}"
            )
        cite_hint = " ".join(f"`[{i}]`" for i in range(1, min(len(hits), 2) + 1))
        lines.append(
            f"\n*点击上方 {cite_hint} 引用徽章，即可在右侧抽屉直接查看服务端渲染的高亮 PDF 原页 PNG。*"
        )
        return "\n".join(lines)


_OLD_CITE_RE = re.compile(r"\[\d+\]")


def strip_old_citations(text: str) -> str:
    """Remove prior-turn [n] citation anchors before injecting history into next turn."""
    return re.sub(r"[ \t]{2,}", " ", _OLD_CITE_RE.sub("", text or "")).strip()


class OpenAICompatLLM:
    """Async DeepSeek / OpenAI-compatible client with real SSE streaming and prompt cache usage."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        timeout_seconds: float = 90.0,
        max_tokens: int = 4096,
    ) -> None:
        self.api_key = api_key.strip()
        base = base_url.rstrip("/")
        self.endpoint = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens

    def build_messages(
        self,
        *,
        query: str,
        state: str,
        hits: list[RetrievalHit],
        comparability: dict[str, object],
        history: list[dict[str, str]] | None = None,
    ) -> list[dict[str, str]]:
        evidence_blocks: list[str] = []
        for idx, h in enumerate(hits, start=1):
            evidence_blocks.append(
                f"[{idx}] 文献: {h.short_label} | 分类: {h.category_label} | 章节: {h.section} | PDF 第 {h.page_num} 页\n"
                f"原文片段: {h.text}"
            )
        evidence_text = "\n\n".join(evidence_blocks)

        system_prompt = (
            "你是专业科研文献研读助手 ScholarRAG，面向极地遥感与海冰研究者直接、清晰地综合回答问题。\n"
            "写作规范：\n"
            "1. 直接输出有信息密度的学术归纳，提炼关键机理、算法步骤、核心参数与物理尺度，自然融入 `[1]`、`[2]` 等引用编号（必须严格对应提供的证据序号，严禁编造或越界）。\n"
            "2. 禁止过度防御与套话，但坚守参数诚实边界：严禁单独列出“证据局限说明 / 未提及清单”等免责小节；但若用户明确追问某个具体超参数、常数或实验数值（如学习率、dropout、特定频段常数）而给定原文片段中未出现，必须明确声明「当前检索到的原文片段未提及该具体参数」，严禁凭先验记忆补全编造。\n"
            "3. 规范使用 GFM Markdown 表格对比多篇方法（每行必须独立换行，含 `| --- | --- |` 分隔行，单元格内不加多余换行）；数学公式统一用标准 LaTeX 格式书写（行内 `$...$`，独立公式 `$$...$$`，例如 `$N(>L)/N_0 = C_0 L^{-D}$`）。\n"
            "4. 历史对话中的旧引用编号已移除；本轮回答中的所有 `[编号]` 必须严格对应本轮新提供的原文证据 `[1]..[N]`，严禁沿用上一轮的编号对应关系。\n"
            "5. 领域缩写严禁误译：LSF = 最小二乘拟合（Least Squares Fit），MLE = 最大似然估计（Maximum Likelihood Estimation），FSD = 浮冰尺寸分布（Floe Size Distribution），MIZ = 边缘冰区（Marginal Ice Zone）。"
        )
        comp_block = ""
        if comparability and comparability.get("ban_ranking"):
            comp_reason = str(comparability.get("reason") or "涉及异构传感器、研究区域或评价口径").strip()
            comp_block = (
                f"\n[系统可比性红线（强制遵守）]：{comp_reason}\n"
                "禁止对不同数据集/传感器/评价口径的论文做横向性能排名或下「某方法全面优于另一方法」的结论；"
                "必须在对比表或结论中并列标明各自的传感器/分辨率/数据集条件并提醒不可直接比较。\n"
            )
        user_prompt = (
            f"当前状态: {state}\n"
            f"用户问题: {query}\n"
            f"{comp_block}\n"
            f"检索到的原文证据：\n{evidence_text}"
        )
        msgs: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            for item in history[-6:]:
                role = item.get("role")
                content = strip_old_citations(item.get("content") or "")
                if role in {"user", "assistant"} and content:
                    msgs.append({"role": role, "content": content[:1200]})
        msgs.append({"role": "user", "content": user_prompt})
        return msgs

    def attach_cache(self, cache: object | None) -> None:
        self.cache = cache

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> AsyncIterator[dict[str, object]]:
        import time
        from scholar_rag.providers.llm_cache import (
            record_llm_usage,
            record_stage_latency,
        )

        eff_max_tokens = max_tokens or self.max_tokens
        t0 = time.perf_counter()
        cache = getattr(self, "cache", None)
        cache_key = None
        if cache is not None and getattr(cache, "enabled", False):
            cache_key = cache.make_key(
                self.model,
                messages,
                temperature=temperature,
                max_tokens=eff_max_tokens,
            )
            cached = cache.get(cache_key)
            if cached is not None:
                usage_obj = LLMUsageStats(
                    prompt_tokens=cached["prompt_tokens"],
                    completion_tokens=cached["completion_tokens"],
                    cache_hit_tokens=cached["cache_hit_tokens"],
                    cache_miss_tokens=max(0, cached["prompt_tokens"] - cached["cache_hit_tokens"]),
                )
                record_llm_usage(
                    prompt_tokens=usage_obj.prompt_tokens,
                    completion_tokens=usage_obj.completion_tokens,
                    cache_hit_tokens=usage_obj.cache_hit_tokens,
                    cache_miss_tokens=usage_obj.cache_miss_tokens,
                    local_cache_hit=True,
                )
                record_stage_latency("llm_stream_ms", (time.perf_counter() - t0) * 1000.0)
                yield {"type": "usage", "usage": usage_obj, "local_cache_hit": True}
                if cached["text"]:
                    yield {"type": "token", "text": cached["text"]}
                return

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": eff_max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        parts: list[str] = []
        last_usage: LLMUsageStats | None = None
        hit_length_limit = False

        from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential

        def _is_retryable(exc: BaseException) -> bool:
            if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
                return True
            if isinstance(exc, httpx.HTTPStatusError):
                return exc.response.status_code in (429, 500, 502, 503, 504)
            return False

        emitted_any = False
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(3),
                wait=wait_exponential(multiplier=0.8, min=0.8, max=6.0),
                retry=retry_if_exception(lambda e: (not emitted_any) and _is_retryable(e)),
                reraise=True,
            ):
                with attempt:
                    async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                        async with client.stream("POST", self.endpoint, json=payload, headers=headers) as resp:
                            resp.raise_for_status()
                            async for line in resp.aiter_lines():
                                if not line.startswith("data: "):
                                    continue
                                data_str = line[6:].strip()
                                if data_str == "[DONE]":
                                    break
                                chunk = json.loads(data_str)
                                if chunk.get("usage"):
                                    u = chunk["usage"]
                                    last_usage = LLMUsageStats(
                                        prompt_tokens=int(u.get("prompt_tokens", 0) or 0),
                                        completion_tokens=int(u.get("completion_tokens", 0) or 0),
                                        cache_hit_tokens=int(u.get("prompt_cache_hit_tokens", 0) or 0),
                                        cache_miss_tokens=int(u.get("prompt_cache_miss_tokens", 0) or 0),
                                    )
                                    yield {"type": "usage", "usage": last_usage}
                                choices = chunk.get("choices") or []
                                if choices:
                                    delta = (choices[0].get("delta") or {}).get("content")
                                    if delta:
                                        emitted_any = True
                                        parts.append(delta)
                                        yield {"type": "token", "text": delta}
                                    if choices[0].get("finish_reason") == "length":
                                        hit_length_limit = True
                                        warn_msg = "\n\n> ⚠️ 输出达到单次长度上限，如需继续展开后续内容，可直接追问「继续补充剩余部分」。"
                                        parts.append(warn_msg)
                                        yield {"type": "token", "text": warn_msg}
        finally:
            if last_usage is not None:
                record_llm_usage(
                    prompt_tokens=last_usage.prompt_tokens,
                    completion_tokens=last_usage.completion_tokens,
                    cache_hit_tokens=last_usage.cache_hit_tokens,
                    cache_miss_tokens=last_usage.cache_miss_tokens,
                    local_cache_hit=False,
                )
            elif parts:
                record_llm_usage(local_cache_hit=False)
            record_stage_latency("llm_stream_ms", (time.perf_counter() - t0) * 1000.0)

        full_text = "".join(parts)
        if (
            cache is not None
            and cache_key is not None
            and getattr(cache, "enabled", False)
            and full_text.strip()
            and not hit_length_limit
        ):
            cache.put(
                cache_key,
                model=self.model,
                text=full_text,
                prompt_tokens=last_usage.prompt_tokens if last_usage else 0,
                completion_tokens=last_usage.completion_tokens if last_usage else 0,
                cache_hit_tokens=last_usage.cache_hit_tokens if last_usage else 0,
            )

    async def complete_text(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        parts: list[str] = []
        async for item in self.stream_chat(messages, temperature=temperature, max_tokens=max_tokens):
            if item["type"] == "token":
                parts.append(str(item["text"]))
        return "".join(parts).strip()

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] = "auto",
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        import time
        from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential
        from scholar_rag.providers.llm_cache import (
            record_llm_usage,
            record_stage_latency,
        )

        eff_max_tokens = max_tokens or min(self.max_tokens, 2048)
        t0 = time.perf_counter()
        cache = getattr(self, "cache", None)
        cache_key = None
        if cache is not None and getattr(cache, "enabled", False):
            cache_key = cache.make_key(
                self.model,
                messages,
                temperature=temperature,
                max_tokens=eff_max_tokens,
                tools=tools,
            )
            cached = cache.get(cache_key)
            if cached is not None:
                try:
                    parsed = json.loads(cached["text"])
                except Exception:
                    parsed = {"content": cached["text"], "tool_calls": [], "finish_reason": "stop"}
                record_llm_usage(
                    prompt_tokens=cached["prompt_tokens"],
                    completion_tokens=cached["completion_tokens"],
                    cache_hit_tokens=cached["cache_hit_tokens"],
                    cache_miss_tokens=max(0, cached["prompt_tokens"] - cached["cache_hit_tokens"]),
                    local_cache_hit=True,
                )
                record_stage_latency("llm_tools_ms", (time.perf_counter() - t0) * 1000.0)
                parsed["local_cache_hit"] = True
                parsed["usage"] = {
                    "prompt_tokens": cached["prompt_tokens"],
                    "completion_tokens": cached["completion_tokens"],
                    "cache_hit_tokens": cached["cache_hit_tokens"],
                }
                return parsed

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": eff_max_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        def _is_retryable(exc: BaseException) -> bool:
            if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
                return True
            if isinstance(exc, httpx.HTTPStatusError):
                return exc.response.status_code in (429, 500, 502, 503, 504)
            return False

        data: dict[str, Any] = {}
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(3),
                wait=wait_exponential(multiplier=0.8, min=0.8, max=6.0),
                retry=retry_if_exception(_is_retryable),
                reraise=True,
            ):
                with attempt:
                    async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                        resp = await client.post(self.endpoint, json=payload, headers=headers)
                        resp.raise_for_status()
                        data = resp.json()
        finally:
            record_stage_latency("llm_tools_ms", (time.perf_counter() - t0) * 1000.0)

        u = data.get("usage") or {}
        prompt_tok = int(u.get("prompt_tokens", 0) or 0)
        comp_tok = int(u.get("completion_tokens", 0) or 0)
        hit_tok = int(u.get("prompt_cache_hit_tokens", 0) or 0)
        miss_tok = int(u.get("prompt_cache_miss_tokens", 0) or max(0, prompt_tok - hit_tok))
        record_llm_usage(
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            cache_hit_tokens=hit_tok,
            cache_miss_tokens=miss_tok,
            local_cache_hit=False,
        )
        choices = data.get("choices") or []
        msg = (choices[0].get("message") or {}) if choices else {}
        finish_reason = str(choices[0].get("finish_reason") or "stop") if choices else "stop"
        result = {
            "content": str(msg.get("content") or ""),
            "tool_calls": list(msg.get("tool_calls") or []),
            "finish_reason": finish_reason,
            "local_cache_hit": False,
            "usage": {
                "prompt_tokens": prompt_tok,
                "completion_tokens": comp_tok,
                "cache_hit_tokens": hit_tok,
            },
        }
        if cache is not None and cache_key is not None and getattr(cache, "enabled", False):
            cache.put(
                cache_key,
                model=self.model,
                text=json.dumps(
                    {
                        "content": result["content"],
                        "tool_calls": result["tool_calls"],
                        "finish_reason": result["finish_reason"],
                    },
                    ensure_ascii=False,
                ),
                prompt_tokens=prompt_tok,
                completion_tokens=comp_tok,
                cache_hit_tokens=hit_tok,
            )
        return result
