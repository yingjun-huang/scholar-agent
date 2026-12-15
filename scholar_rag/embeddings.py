"""Local pre-cached BGE-M3 ONNX embedder and BGE-Reranker-Base scorer (HF_HUB_OFFLINE=1)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Protocol

import numpy as np

from scholar_rag.providers.gpu_guard import adaptive_batch_size, run_with_oom_fallback


class EmbedderProtocol(Protocol):
    dim: int

    def encode_texts(self, texts: list[str], batch_size: int = 8) -> np.ndarray: ...
    def encode_query(self, query: str) -> np.ndarray: ...


class RerankerProtocol(Protocol):
    def score(self, query: str, passages: list[str], batch_size: int = 16) -> list[float]: ...


class LocalBgeM3OnnxEmbedder:
    """Loads pre-cached BAAI/bge-m3 ONNX weights without network calls or PyTorch fallback."""

    dim: int = 1024

    def __init__(self, snapshot_dir: Path, max_length: int = 512) -> None:
        if os.name == "nt":
            try:
                import torch

                torch_lib = Path(torch.__file__).resolve().parent / "lib"
                if torch_lib.exists():
                    if hasattr(os, "add_dll_directory"):
                        os.add_dll_directory(str(torch_lib))
                    os.environ["PATH"] = str(torch_lib) + os.pathsep + os.environ.get("PATH", "")
            except Exception:
                pass

        import onnxruntime as ort
        from tokenizers import Tokenizer

        if os.name == "nt" and hasattr(ort, "preload_dlls"):
            try:
                import torch

                torch_lib = Path(torch.__file__).resolve().parent / "lib"
                if torch_lib.exists():
                    ort.preload_dlls(cuda=True, cudnn=True, directory=str(torch_lib))
            except Exception:
                pass

        self.snapshot_dir = Path(snapshot_dir)
        onnx_path = self.snapshot_dir / "onnx" / "model.onnx"
        tok_path = self.snapshot_dir / "onnx" / "tokenizer.json"
        if not tok_path.exists():
            tok_path = self.snapshot_dir / "tokenizer.json"
        if not onnx_path.exists():
            raise FileNotFoundError(f"Missing bge-m3 ONNX model at {onnx_path}")
        if not tok_path.exists():
            raise FileNotFoundError(f"Missing bge-m3 tokenizer.json at {tok_path}")

        self.tokenizer = Tokenizer.from_file(str(tok_path))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")

        available = ort.get_available_providers()
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in available else ["CPUExecutionProvider"]
        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(str(onnx_path), sess_options=sess_opts, providers=providers)
        self.output_names = [o.name for o in self.session.get_outputs()]
        self.onnx_path = onnx_path

    def _encode_chunk_batch(self, batch: list[str]) -> np.ndarray:
        encs = self.tokenizer.encode_batch(batch)
        input_ids = np.asarray([e.ids for e in encs], dtype=np.int64)
        attention_mask = np.asarray([e.attention_mask for e in encs], dtype=np.int64)
        outputs = self.session.run(
            None,
            {"input_ids": input_ids, "attention_mask": attention_mask},
        )
        if "sentence_embedding" in self.output_names:
            vec = outputs[self.output_names.index("sentence_embedding")]
        else:
            vec = outputs[0][:, 0, :]
        vec = np.asarray(vec, dtype=np.float32)
        norms = np.linalg.norm(vec, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return vec / norms

    def encode_texts(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        eff_bs = min(batch_size, adaptive_batch_size(batch_size, floor=4))
        order = sorted(range(len(texts)), key=lambda idx: len(texts[idx]))
        sorted_texts = [texts[idx] for idx in order]

        def _run_bs(bs: int) -> np.ndarray:
            vecs = [self._encode_chunk_batch(sorted_texts[i : i + bs]) for i in range(0, len(sorted_texts), bs)]
            return np.vstack(vecs)

        stacked = run_with_oom_fallback(_run_bs, initial_batch=eff_bs)
        restored = np.empty_like(stacked)
        for sorted_pos, orig_idx in enumerate(order):
            restored[orig_idx] = stacked[sorted_pos]
        return restored

    def encode_query(self, query: str) -> np.ndarray:
        return self.encode_texts([query], batch_size=1)[0]


class LocalBgeReranker:
    """Loads pre-cached BAAI/bge-reranker-base safetensors locally with max_length=512."""

    def __init__(self, snapshot_dir: Path, max_length: int = 512) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.snapshot_dir = Path(snapshot_dir)
        if not self.snapshot_dir.exists():
            raise FileNotFoundError(f"Missing bge-reranker-base snapshot at {self.snapshot_dir}")

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.max_length = min(512, max_length)
        self.tokenizer = AutoTokenizer.from_pretrained(str(self.snapshot_dir), local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            str(self.snapshot_dir), local_files_only=True
        ).to(self.device)
        self.model.eval()

    def score(self, query: str, passages: list[str], batch_size: int = 16) -> list[float]:
        if not passages:
            return []
        eff_bs = min(batch_size, adaptive_batch_size(batch_size, floor=4))

        def _score_on(dev: str, bs: int) -> list[float]:
            if dev != self.device:
                self.model = self.model.to(dev)
                self.device = dev
            scores: list[float] = []
            with self.torch.no_grad():
                for i in range(0, len(passages), bs):
                    batch_passages = passages[i : i + bs]
                    pairs = [[query, p] for p in batch_passages]
                    inputs = self.tokenizer(
                        pairs,
                        padding=True,
                        truncation=True,
                        max_length=self.max_length,
                        return_tensors="pt",
                    ).to(self.device)
                    logits = self.model(**inputs, return_dict=True).logits.view(-1).float()
                    probs = self.torch.sigmoid(logits).cpu().tolist()
                    scores.extend(float(x) for x in probs)
            return scores

        return run_with_oom_fallback(
            lambda bs: _score_on(self.device, bs),
            initial_batch=eff_bs,
            on_cpu_fallback=lambda: _score_on("cpu", 4),
        )


class DeterministicTestEmbedder:
    """Fast deterministic n-gram hash embedder strictly for offline unit tests (never production)."""

    dim: int = 1024

    def encode_texts(self, texts: list[str], batch_size: int = 8) -> np.ndarray:
        vecs = np.zeros((len(texts), self.dim), dtype=np.float32)
        for idx, text in enumerate(texts):
            low = text.lower()
            tokens = [low[i : i + 2] for i in range(max(1, len(low) - 1))] + low.split()
            for tok in tokens:
                h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest(), "little")
                vecs[idx, h % self.dim] += 1.0
            norm = np.linalg.norm(vecs[idx])
            if norm > 0:
                vecs[idx] /= norm
        return vecs

    def encode_query(self, query: str) -> np.ndarray:
        return self.encode_texts([query], batch_size=1)[0]


class LexicalTestReranker:
    """Deterministic lexical overlap reranker strictly for offline unit tests."""

    def score(self, query: str, passages: list[str], batch_size: int = 16) -> list[float]:
        q_chars = set(query.lower().replace(" ", ""))
        out: list[float] = []
        for p in passages:
            p_low = p.lower()
            if not q_chars:
                out.append(0.0)
                continue
            overlap = sum(1 for ch in q_chars if ch in p_low) / max(1, len(q_chars))
            out.append(round(min(0.99, overlap), 4))
        return out
