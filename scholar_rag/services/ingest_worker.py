"""Persistent background PDF ingestion worker backed by SQLite ingest_jobs and EventBus SSE."""

from __future__ import annotations

import logging
import queue
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from scholar_rag.ingest import ingest_uploaded_pdf
from scholar_rag.services.event_bus import EventBus
from scholar_rag.storage.repository import ScholarRepository

logger = logging.getLogger(__name__)

_STAGE_PROGRESS: dict[str, int] = {
    "QUEUED": 5,
    "PARSING": 25,
    "CHUNKING": 45,
    "EMBEDDING": 70,
    "PROFILING": 85,
    "INDEXING": 92,
    "READY": 100,
}


@dataclass
class _IngestTask:
    job_id: str
    pdf_path: Path
    category: str
    done_event: threading.Event | None = None
    error: str = ""
    paper_row: dict[str, Any] | None = None


class IngestWorker:
    """Single-worker background ingestion queue preventing SQLite write & GPU/Qdrant lock contention."""

    def __init__(
        self,
        *,
        db: ScholarRepository,
        uploads_root: Path,
        embedder: Any,
        event_bus: EventBus,
        vector_store: Any = None,
        index_lock: threading.Lock | None = None,
        on_indexed: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.db = db
        self.uploads_root = Path(uploads_root)
        self.embedder = embedder
        self.event_bus = event_bus
        self.vector_store = vector_store
        self.index_lock = index_lock or threading.Lock()
        self.on_indexed = on_indexed

        self._queue: queue.Queue[_IngestTask | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> None:
        if self._running and self._thread and self._thread.is_alive():
            return
        self._recover_orphans()
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="ScholarIngestWorker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        if not self._running:
            return
        self._running = False
        self._queue.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def _recover_orphans(self) -> None:
        try:
            orphans = self.db.list_orphan_ingest_jobs()
        except Exception:
            return
        for row in orphans:
            jid = str(row["job_id"])
            err = "服务重启导致后台入库任务中断，请重新上传"
            self.db.update_ingest_job(jid, status="FAILED", stage="INTERRUPTED", error=err)
            self.event_bus.publish(
                "warning",
                "ingest_worker",
                "ingest_job",
                f"入库任务 {row['filename']} 因服务重启已标记中断",
                data={"job_id": jid, "status": "FAILED", "stage": "INTERRUPTED", "progress": 0, "error": err},
            )

    def _emit_stage(self, job_id: str, filename: str, stage: str, *, status: str = "RUNNING", error: str = "", paper_row: dict[str, Any] | None = None) -> None:
        progress = _STAGE_PROGRESS.get(stage, 50 if status == "RUNNING" else (100 if status == "READY" else 0))
        fields: dict[str, Any] = {"status": status, "stage": stage, "progress": progress}
        if error:
            fields["error"] = error
        if paper_row:
            fields["doc_id"] = str(paper_row.get("doc_id") or "")
            fields["paper_id"] = paper_row.get("paper_id") or paper_row.get("id")
        self.db.update_ingest_job(job_id, **fields)
        payload = {
            "job_id": job_id,
            "filename": filename,
            "status": status,
            "stage": stage,
            "progress": progress,
            "doc_id": fields.get("doc_id", ""),
            "paper_id": fields.get("paper_id"),
            "error": error,
        }
        level = "error" if status == "FAILED" else "info"
        self.event_bus.publish(level, "ingest_worker", "ingest_job", f"[{stage}] {filename}", data=payload)

    def _run_task(self, task: _IngestTask) -> None:
        filename = task.pdf_path.name
        try:
            if not self.db.get_ingest_job(task.job_id):
                return
            self._emit_stage(task.job_id, filename, "PARSING", status="RUNNING")

            def _on_stage(stage: str) -> None:
                self._emit_stage(task.job_id, filename, stage, status="RUNNING")

            with self.index_lock:
                persisted = ingest_uploaded_pdf(
                    task.pdf_path,
                    self.uploads_root,
                    self.db,
                    self.embedder,
                    category=task.category,
                    on_stage=_on_stage,
                )
                if self.on_indexed is not None:
                    self.on_indexed(persisted)

            task.paper_row = persisted
            self._emit_stage(task.job_id, filename, "READY", status="READY", paper_row=persisted)
        except Exception as exc:
            logger.exception("Ingest job %s failed", task.job_id)
            task.error = str(exc)
            self._emit_stage(task.job_id, filename, "FAILED", status="FAILED", error=task.error)
        finally:
            if task.done_event is not None:
                task.done_event.set()

    def _loop(self) -> None:
        while self._running:
            try:
                task = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if task is None:
                self._queue.task_done()
                break
            try:
                self._run_task(task)
            finally:
                self._queue.task_done()

    def enqueue(
        self,
        pdf_path: Path,
        *,
        category: str = "用户上传",
        filename: str | None = None,
        wait: bool = False,
        timeout_seconds: float = 180.0,
    ) -> dict[str, Any]:
        """Queue a PDF ingestion job; optionally wait synchronously for legacy callers."""
        if not self._running:
            self.start()
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        disp_name = filename or pdf_path.name
        self.db.create_ingest_job(
            {
                "job_id": job_id,
                "filename": disp_name,
                "category": category,
                "file_path": str(pdf_path),
                "status": "QUEUED",
                "stage": "QUEUED",
                "progress": 5,
            }
        )
        self.event_bus.publish(
            "info",
            "ingest_worker",
            "ingest_job",
            f"[QUEUED] {disp_name}",
            data={"job_id": job_id, "filename": disp_name, "status": "QUEUED", "stage": "QUEUED", "progress": 5},
        )
        done_ev = threading.Event() if wait else None
        task = _IngestTask(job_id=job_id, pdf_path=pdf_path, category=category, done_event=done_ev)
        self._queue.put(task)
        if wait and done_ev is not None:
            finished = done_ev.wait(timeout=timeout_seconds)
            if not finished:
                raise TimeoutError(f"入库任务超时（>{timeout_seconds}s）: {job_id}")
            if task.error:
                raise RuntimeError(task.error)
        return self.db.get_ingest_job(job_id) or {"job_id": job_id, "status": "QUEUED"}

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return self.db.get_ingest_job(job_id)

    def list_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        return self.db.list_ingest_jobs(limit=limit)
