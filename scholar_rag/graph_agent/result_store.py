"""Session-scoped structured ResultStore backing `result_ref` handles & final-answer artifact injection."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StoredResult(BaseModel):
    """Full structured payload stored behind an opaque `ref_NNNN` handle."""

    model_config = ConfigDict(extra="forbid")

    result_ref: str
    tool_name: str
    summary: str = ""
    data: Any = None
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    promote_to_synthesis: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ResultStore:
    """In-memory per-run artifact registry supporting paginated `read_result` inspection & synthesis ledger."""

    def __init__(self) -> None:
        self._seq = 0
        self._items: dict[str, StoredResult] = {}
        self._order: list[str] = []

    def save(
        self,
        *,
        tool_name: str,
        summary: str,
        data: Any,
        source_refs: list[dict[str, Any]] | None = None,
        promote_to_synthesis: bool = False,
    ) -> StoredResult:
        self._seq += 1
        ref = f"ref_{self._seq:04d}"
        rec = StoredResult(
            result_ref=ref,
            tool_name=tool_name,
            summary=summary,
            data=data,
            source_refs=list(source_refs or []),
            promote_to_synthesis=promote_to_synthesis,
        )
        self._items[ref] = rec
        self._order.append(ref)
        return rec

    def get(self, result_ref: str) -> StoredResult | None:
        return self._items.get(result_ref)

    def read_slice(self, result_ref: str, *, offset: int = 0, limit: int = 10) -> dict[str, Any]:
        rec = self._items.get(result_ref)
        if rec is None:
            return {"found": False, "error": f"Unknown result_ref: {result_ref}"}

        data = rec.data
        offset = max(0, int(offset))
        limit = max(1, min(30, int(limit)))

        if isinstance(data, dict):
            for key in ("assets", "sections", "top_cited", "cites", "cited_by", "co_cited", "hits", "papers", "rows"):
                val = data.get(key)
                if isinstance(val, list):
                    return {
                        "found": True,
                        "result_ref": result_ref,
                        "tool_name": rec.tool_name,
                        "list_key": key,
                        "total": len(val),
                        "offset": offset,
                        "items": val[offset : offset + limit],
                    }
            return {"found": True, "result_ref": result_ref, "tool_name": rec.tool_name, "data": data}
        if isinstance(data, list):
            return {
                "found": True,
                "result_ref": result_ref,
                "tool_name": rec.tool_name,
                "total": len(data),
                "offset": offset,
                "items": data[offset : offset + limit],
            }
        return {"found": True, "result_ref": result_ref, "tool_name": rec.tool_name, "data": data}

    def list_synthesis_artifacts(self, *, max_items: int = 12) -> list[StoredResult]:
        promoted = [self._items[r] for r in self._order if self._items[r].promote_to_synthesis]
        return promoted[-max_items:]

    def all_refs(self) -> list[str]:
        return list(self._order)
