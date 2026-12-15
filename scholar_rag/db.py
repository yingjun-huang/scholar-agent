"""Backward-compatible facade exporting ScholarDB backed by storage.ScholarRepository (v3)."""

from __future__ import annotations

from scholar_rag.storage.repository import ScholarRepository as ScholarDB, utc_now_iso
from scholar_rag.storage.schema import SCHEMA_VERSION

__all__ = ["SCHEMA_VERSION", "ScholarDB", "utc_now_iso"]
