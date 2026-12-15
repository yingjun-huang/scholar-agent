"""Risk-gated NLI faithfulness verification backed by Evidence + Verified Tool Artifacts."""

from __future__ import annotations

import json
import re
from typing import Any

from scholar_rag.llm import OpenAICompatLLM

_NUMERIC_CLAIM_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|mIoU|IoU|OA|F1|RMSE|MAE|km|m|Hz|GHz|篇|次)\b", re.I)
_CITE_NUM_RE = re.compile(r"\[(\d+)\]")


def deterministic_citation_check(answer_md: str, evidence_count: int) -> list[str]:
    """Verify inline [n] citations stay strictly within [1..evidence_count]."""
    warnings: list[str] = []
    if not answer_md or evidence_count <= 0:
        return warnings
    cited = {int(m) for m in _CITE_NUM_RE.findall(answer_md)}
    oob = sorted(n for n in cited if n < 1 or n > evidence_count)
    if oob:
        warnings.append(f"存在越界引用编号 {oob}（有效范围 1..{evidence_count}）")
    return warnings


async def verify_faithfulness(
    *,
    query: str,
    answer_md: str,
    evidence_items: list[dict[str, Any]],
    ranking_pressure: str,
    llm_mode: str,
    live_llm: OpenAICompatLLM | None,
    tool_artifacts: list[dict[str, Any]] | None = None,
    faithfulness_mode: str = "risk_gated_nli",
) -> tuple[str, list[str]]:
    """Run zero-cost checks + risk-gated LLM NLI audit over both Evidence & ResultStore Tool Artifacts."""
    warnings = deterministic_citation_check(answer_md, len(evidence_items))
    if not answer_md or (not evidence_items and not tool_artifacts):
        return "skipped", warnings

    if faithfulness_mode == "citation_bounds_only":
        return ("deterministic_ok" if not warnings else "warning"), warnings

    has_numeric = bool(_NUMERIC_CLAIM_RE.search(answer_md))
    high_risk = has_numeric or (ranking_pressure in {"implicit", "explicit"}) or faithfulness_mode == "strict_numeric_nli"
    if not high_risk:
        return ("deterministic_ok" if not warnings else "warning"), warnings

    if llm_mode != "live" or live_llm is None or not live_llm.api_key:
        return ("deterministic_ok" if not warnings else "warning"), warnings

    ev_lines = [
        f"[{idx + 1}] {e.get('paperTitle', '')}: {str(e.get('content', ''))[:420]}"
        for idx, e in enumerate(evidence_items[:12])
    ]
    art_lines: list[str] = []
    for art in (tool_artifacts or [])[:8]:
        art_json = json.dumps(art.get("data"), ensure_ascii=False)[:1100]
        art_lines.append(f"[{art.get('result_ref')} | {art.get('tool_name')}]: {art_json}")

    sys_prompt = (
        "你是科研问答忠实度（NLI）复核器。请同时比对「回答」与「原文证据片段」以及「已核验工具产物（表格/引文排行/精确计算）」：\n"
        "- 若关键数值、模型名称、引文统计与原文或工具产物一致（或回答如实说明原文未提及），判 entailed；\n"
        "- 若存在明确冲突/编造数字，判 contradicted。\n"
        '仅输出合法 JSON：{"status": "entailed|warning|contradicted", "issue": "若无问题留空，有问题限30字内说明"}'
    )
    usr_prompt = (
        f"问题：{query}\n\n回答（节选）：\n{answer_md[:1900]}\n\n"
        "原文片段：\n" + ("\n".join(ev_lines) or "（无）") +
        "\n\n已核验工具产物：\n" + ("\n".join(art_lines) or "（无）")
    )
    try:
        raw = await live_llm.complete_text(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
            temperature=0.0,
            max_tokens=220,
        )
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return "deterministic_ok", warnings
        obj = json.loads(m.group(0))
        st = str(obj.get("status") or "entailed").strip()
        if st not in {"entailed", "warning", "contradicted"}:
            st = "entailed"
        issue = str(obj.get("issue") or "").strip()
        if issue and st != "entailed":
            warnings.append(f"NLI 复核提示：{issue}")
        return st, warnings
    except Exception:
        return ("deterministic_ok" if not warnings else "warning"), warnings
