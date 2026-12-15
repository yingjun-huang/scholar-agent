"""Three-layer session & cross-session vector memory, security write-gate, and TokenBudget allocator."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from scholar_rag.storage.repository import ScholarRepository, utc_now_iso

MEMORY_TYPES: tuple[str, ...] = (
    "research_focus",
    "method_preference",
    "citation_format",
    "dataset_scope",
    "confirmed_decision",
    "open_question",
    "exclusion_rule",
    "workflow_habit",
)

# Case-sensitive JWT & secret detectors (multiline-safe)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_API_KEY_RE = re.compile(r"(?:\bsk-[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._\-]{16,}|ghp_[A-Za-z0-9]{16,})")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_CHITCHAT_RE = re.compile(r"^(?:你好|hello|hi|谢谢|thank(?:s|\s+you)|好的|ok|收到|再见|测试)[!！。.\s]*$", re.I)
_PREFERENCE_CUE_RE = re.compile(
    r"(?:偏好|习惯|优先|只看|仅看|排除|不要|不用|格式|GB/T|APA|IEEE|重点关注|聚焦|长期关注|研究方向|喜欢用|以后)",
    re.I,
)


def _char_bigrams(text: str) -> set[str]:
    clean = re.sub(r"\s+", "", (text or "").lower())
    if len(clean) <= 1:
        return {clean} if clean else set()
    return {clean[i : i + 2] for i in range(len(clean) - 1)}


def jaccard_similarity(a: str, b: str) -> float:
    sa, sb = _char_bigrams(a), _char_bigrams(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def is_safe_memory_candidate(text: str) -> tuple[bool, str]:
    """Security & low-value write gate blocking secrets, PII, chitchat, and citation dumps."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if len(t) < 8 or len(t) > 420:
        return False, "length_out_of_bounds"
    if _JWT_RE.search(t) or _API_KEY_RE.search(t):
        return False, "secret_or_token"
    if _EMAIL_RE.search(t) or _PHONE_RE.search(t):
        return False, "pii"
    if _CHITCHAT_RE.match(t):
        return False, "chitchat"
    if len(re.findall(r"\[\d+\]", t)) >= 3:
        return False, "verbatim_citation_dump"
    return True, "ok"


def compact_history_60_40(messages: list[dict[str, str]], max_chars: int = 3600) -> list[dict[str, str]]:
    """Preserve opening context (~40%) and latest turns (~60%) when history exceeds budget."""
    if not messages:
        return []
    total = sum(len(m.get("content") or "") for m in messages)
    if total <= max_chars:
        return messages
    head_budget = int(max_chars * 0.40)
    tail_budget = max_chars - head_budget

    head: list[dict[str, str]] = []
    used_h = 0
    for m in messages:
        txt = m.get("content") or ""
        if used_h + len(txt) > head_budget and head:
            break
        head.append({"role": m["role"], "content": txt[:head_budget]})
        used_h += len(txt)

    tail: list[dict[str, str]] = []
    used_t = 0
    for m in reversed(messages[len(head) :]):
        txt = m.get("content") or ""
        if used_t + len(txt) > tail_budget and tail:
            break
        tail.append({"role": m["role"], "content": txt[:tail_budget]})
        used_t += len(txt)
    tail.reverse()
    if len(head) + len(tail) < len(messages):
        return head + [{"role": "system", "content": "（前序中间轮次已压缩摘要）"}] + tail
    return head + tail


@dataclass(frozen=True)
class TokenBudget:
    """Explicit segmented character budget for final synthesis prompt assembly (never mutates UI evidence)."""

    system_chars: int = 1600
    memory_chars: int = 1200
    evidence_and_artifacts_chars: int = 16000
    history_chars: int = 2200


def allocate_context_budget(
    *,
    system_prompt: str,
    memory_lines: list[str],
    evidence_blocks: list[str],
    artifact_blocks: list[str],
    history: list[dict[str, str]],
    budget: TokenBudget | None = None,
) -> dict[str, Any]:
    """Pack system, memory, evidence+artifacts, and history strictly inside segmented TokenBudget."""
    b = budget or TokenBudget()
    sys_out = system_prompt[: b.system_chars]

    mem_kept: list[str] = []
    mem_used = 0
    for ln in memory_lines:
        s = (ln or "").strip()
        if not s:
            continue
        if mem_used + len(s) + 1 > b.memory_chars:
            break
        mem_kept.append(s)
        mem_used += len(s) + 1

    # Give verified Tool Artifacts reserved headroom (up to 40% of evidence_and_artifacts budget)
    art_cap = int(b.evidence_and_artifacts_chars * 0.40)
    art_kept: list[str] = []
    art_used = 0
    for ab in artifact_blocks:
        if art_used >= art_cap:
            break
        take = ab[: min(len(ab), max(350, art_cap - art_used))]
        art_kept.append(take)
        art_used += len(take)

    ev_cap = max(1200, b.evidence_and_artifacts_chars - art_used)
    ev_kept: list[str] = []
    ev_used = 0
    for eb in evidence_blocks:
        if ev_used >= ev_cap:
            break
        take = eb[: min(len(eb), max(280, ev_cap - ev_used))]
        ev_kept.append(take)
        ev_used += len(take)

    hist_out = compact_history_60_40(history, max_chars=b.history_chars)
    return {
        "system": sys_out,
        "memory_block": "\n".join(mem_kept),
        "evidence_blocks": ev_kept,
        "artifact_blocks": art_kept,
        "history": hist_out,
    }


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-8 or nb <= 1e-8:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


class SessionMemoryService:
    """Three-layer session & cross-session semantic memory with security gate & time decay."""

    def __init__(self, db: ScholarRepository, *, embedder: Any = None) -> None:
        self.db = db
        self.embedder = embedder

    def _encode_vec(self, text: str) -> bytes | None:
        if self.embedder is None or not text.strip():
            return None
        try:
            vec = self.embedder.encode_query(text[:400])
            return np.asarray(vec, dtype=np.float32).tobytes()
        except Exception:
            return None

    def load(self, session_id: int | None) -> dict[str, Any]:
        if not session_id:
            return {"rolling_summary": "", "state": {}, "items": [], "long_term": []}
        with self.db.connection(write=False) as conn:
            row = conn.execute(
                "SELECT rolling_summary, state_json, items_json FROM pa_session_memories WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            legacy_row = conn.execute(
                "SELECT active_paper_ids_json, active_topic FROM pa_session_state WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            lt_rows = conn.execute(
                "SELECT id, scope, memory_type, content, reason, importance, confidence, updated_at FROM pa_memories WHERE session_id = ? ORDER BY id DESC LIMIT 20;",
                (session_id,),
            ).fetchall()
        long_term = [dict(r) for r in lt_rows]
        if not row:
            state: dict[str, Any] = {}
            if legacy_row:
                state = {
                    "active_paper_ids": json.loads(legacy_row["active_paper_ids_json"] or "[]"),
                    "active_topic": str(legacy_row["active_topic"] or ""),
                }
            return {"rolling_summary": "", "state": state, "items": [], "long_term": long_term}
        try:
            state = json.loads(row["state_json"] or "{}")
        except Exception:
            state = {}
        try:
            items = json.loads(row["items_json"] or "[]")
        except Exception:
            items = []

        now_ts = time.time()
        scored_items: list[dict[str, Any]] = []
        for it in items:
            age_h = max(0.0, (now_ts - float(it.get("ts") or now_ts)) / 3600.0)
            decay = math.exp(-0.693 * age_h / 24.0)
            eff = float(it.get("importance") or 0.7) * decay
            if eff >= 0.15:
                it_copy = dict(it)
                it_copy["effective_score"] = round(eff, 4)
                scored_items.append(it_copy)
        scored_items.sort(key=lambda x: x["effective_score"], reverse=True)
        return {
            "rolling_summary": str(row["rolling_summary"] or ""),
            "state": state,
            "items": scored_items[:12],
            "long_term": long_term,
        }

    def _extract_long_term_candidates(
        self,
        *,
        user_query: str,
        intent: str,
        active_paper_ids: list[int],
        active_topic: str,
        constraints: list[str] | None,
    ) -> list[tuple[str, str, str, float]]:
        """Return [(memory_type, content, reason, importance)] strictly for substantive preferences/decisions/focus."""
        cands: list[tuple[str, str, str, float]] = []
        for c in (constraints or []):
            ok, _ = is_safe_memory_candidate(c)
            if ok:
                cands.append(("method_preference", c.strip(), "用户显式检索约束", 0.85))

        q_clean = re.sub(r"\s+", " ", (user_query or "")).strip()
        if _PREFERENCE_CUE_RE.search(q_clean):
            ok, _ = is_safe_memory_candidate(q_clean)
            if ok:
                mtype = "citation_format" if re.search(r"GB/T|APA|IEEE|引用格式", q_clean, re.I) else (
                    "exclusion_rule" if re.search(r"排除|不要|不用", q_clean) else "method_preference"
                )
                cands.append((mtype, f"用户偏好：{q_clean[:180]}", "用户输入包含长期研究或格式偏好", 0.90))

        if intent in {"balanced_compare", "topical_survey", "panoramic_survey", "paper_deep_dive", "single_paper_audit"} and active_topic:
            note = f"研究焦点：{active_topic[:100]}（关联 {len(set(active_paper_ids))} 篇）"
            ok, _ = is_safe_memory_candidate(note)
            if ok:
                cands.append(("research_focus", note, f"{intent} 会话主题沉淀", 0.78))
        return cands

    def recall_cross_session(
        self,
        query: str,
        *,
        current_session_id: int | None = None,
        scope: str = "library",
        limit: int = 4,
    ) -> list[dict[str, Any]]:
        """Semantic vector recall across other sessions with bigram fallback."""
        q_clean = (query or "").strip()
        if len(q_clean) < 4:
            return []
        with self.db.connection(write=False) as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, scope, memory_type, content, reason, embedding, importance, updated_at
                FROM pa_memories
                WHERE scope = ? AND (? IS NULL OR session_id != ?)
                ORDER BY id DESC LIMIT 120;
                """,
                (scope, current_session_id, current_session_id),
            ).fetchall()
        if not rows:
            return []

        q_vec = None
        if self.embedder is not None:
            try:
                q_vec = np.asarray(self.embedder.encode_query(q_clean[:400]), dtype=np.float32)
            except Exception:
                q_vec = None

        scored: list[tuple[float, dict[str, Any]]] = []
        for r in rows:
            d = dict(r)
            emb_blob = d.pop("embedding", None)
            sim = 0.0
            if q_vec is not None and emb_blob:
                try:
                    m_vec = np.frombuffer(emb_blob, dtype=np.float32)
                    if m_vec.shape == q_vec.shape:
                        sim = _cosine(q_vec, m_vec)
                except Exception:
                    sim = 0.0
            if sim <= 0.0:
                sim = jaccard_similarity(q_clean, str(d.get("content") or ""))
            # Boost user preference memories slightly and require meaningful semantic overlap
            pref_boost = 0.08 if d.get("memory_type") in {"method_preference", "citation_format", "exclusion_rule"} else 0.0
            eff = sim + pref_boost
            if sim >= 0.40 or (pref_boost > 0 and sim >= 0.30):
                d["recall_score"] = round(eff, 4)
                scored.append((eff, d))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def update(
        self,
        session_id: int | None,
        *,
        user_query: str,
        intent: str,
        active_paper_ids: list[int],
        active_topic: str,
        constraints: list[str] | None = None,
        completed: bool = True,
        scope: str = "library",
    ) -> None:
        """Persist working memory & long-term semantic memories strictly on completed turns."""
        if not session_id or not completed:
            return

        cur = self.load(session_id)
        items: list[dict[str, Any]] = list(cur["items"])
        now_ts = time.time()
        cands = self._extract_long_term_candidates(
            user_query=user_query,
            intent=intent,
            active_paper_ids=active_paper_ids,
            active_topic=active_topic,
            constraints=constraints,
        )

        # Update session working items
        for _, note_clean, _, imp in cands:
            merged = False
            for existing in items:
                if jaccard_similarity(existing.get("text", ""), note_clean) >= 0.65:
                    existing["text"] = note_clean
                    existing["ts"] = now_ts
                    existing["importance"] = min(1.0, float(existing.get("importance") or 0.7) + 0.08)
                    merged = True
                    break
            if not merged:
                items.append({"text": note_clean, "ts": now_ts, "importance": imp})

        items = items[-15:]
        uniq_pids = list(dict.fromkeys(int(x) for x in active_paper_ids if int(x) > 0))
        prev_state = dict(cur.get("state") or {})
        decisions = list(prev_state.get("confirmed_decisions") or [])
        for mtype, txt, _, _ in cands:
            if mtype in {"method_preference", "exclusion_rule", "citation_format"} and txt not in decisions:
                decisions.append(txt)
        state = {
            "active_paper_ids": uniq_pids,
            "active_topic": active_topic[:200],
            "last_intent": intent,
            "confirmed_decisions": decisions[-6:],
            "user_preferences": [it["text"] for it in items[:4]],
        }
        prev_sum = cur["rolling_summary"].strip()
        turn_line = f"Q: {user_query[:90]} -> {active_topic[:60]}"
        rolling = (f"{prev_sum} | {turn_line}" if prev_sum else turn_line)[-700:]
        now_iso = utc_now_iso()

        with self.db.connection(write=True) as conn:
            sess = conn.execute("SELECT id, scope FROM pa_chat_sessions WHERE id = ?;", (session_id,)).fetchone()
            if not sess:
                return
            eff_scope = str(sess["scope"] or scope or "library")
            conn.execute(
                """
                INSERT INTO pa_session_memories (session_id, rolling_summary, state_json, items_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    rolling_summary = excluded.rolling_summary,
                    state_json = excluded.state_json,
                    items_json = excluded.items_json,
                    updated_at = excluded.updated_at;
                """,
                (session_id, rolling, json.dumps(state, ensure_ascii=False), json.dumps(items, ensure_ascii=False), now_iso),
            )
            conn.execute(
                """
                INSERT INTO pa_session_state (session_id, active_paper_ids_json, active_topic, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    active_paper_ids_json = excluded.active_paper_ids_json,
                    active_topic = excluded.active_topic,
                    updated_at = excluded.updated_at;
                """,
                (session_id, json.dumps(uniq_pids), active_topic[:200], now_iso),
            )

            # Upsert into pa_memories (with Chinese bigram Jaccard dedup + local vector embedding)
            existing_lt = conn.execute(
                "SELECT id, content, importance FROM pa_memories WHERE session_id = ?;",
                (session_id,),
            ).fetchall()
            for mtype, txt, reason, imp in cands:
                vec_blob = self._encode_vec(txt)
                matched_id: int | None = None
                matched_imp = imp
                for row in existing_lt:
                    if jaccard_similarity(str(row["content"]), txt) >= 0.65:
                        matched_id = int(row["id"])
                        matched_imp = min(1.0, float(row["importance"] or imp) + 0.05)
                        break
                if matched_id is not None:
                    conn.execute(
                        "UPDATE pa_memories SET memory_type = ?, content = ?, reason = ?, embedding = COALESCE(?, embedding), importance = ?, updated_at = ? WHERE id = ?;",
                        (mtype, txt, reason, vec_blob, matched_imp, now_iso, matched_id),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO pa_memories (session_id, scope, memory_type, content, reason, embedding, importance, confidence, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (session_id, eff_scope, mtype, txt, reason, vec_blob, imp, 0.85, now_iso),
                    )
