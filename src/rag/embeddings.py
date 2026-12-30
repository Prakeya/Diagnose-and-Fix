"""Multilingual embedding model wrapper (BAAI/bge-m3 via sentence-transformers)."""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from .config import EmbeddingConfig


class MultilingualEmbedder:
    def __init__(self, cfg: EmbeddingConfig):
        from sentence_transformers import SentenceTransformer

        self.cfg = cfg
        self.model = SentenceTransformer(cfg.model_path, device=cfg.device)
        self.model.max_seq_length = cfg.max_seq_length

    def _prefix(self, texts: list[str], prefix: str) -> list[str]:
        return [prefix + t if prefix else t for t in texts]

    def encode_documents(self, texts: list[str]) -> tuple[np.ndarray, float]:
        return self._encode(texts, self.cfg.document_prefix)

    def encode_queries(self, queries: list[str]) -> tuple[np.ndarray, float]:
        return self._encode(queries, self.cfg.query_prefix)

    def _encode(self, texts: list[str], prefix: str) -> tuple[np.ndarray, float]:
        start = time.perf_counter()
        vectors = self.model.encode(
            self._prefix(texts, prefix),
            batch_size=self.cfg.batch_size,
            normalize_embeddings=self.cfg.normalize_embeddings,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        elapsed = time.perf_counter() - start
        return np.asarray(vectors, dtype=np.float32), elapsed

    def info(self) -> dict[str, Any]:
        get_dim = getattr(
            self.model,
            "get_embedding_dimension",
            self.model.get_sentence_embedding_dimension,
        )
        dim = int(get_dim())
        return {
            "model_name": self.cfg.model_name,
            "model_path": self.cfg.model_path,
            "embedding_dimension": dim,
            "normalize_embeddings": self.cfg.normalize_embeddings,
            "max_seq_length": self.cfg.max_seq_length,
            "device": self.cfg.device,
            "query_prefix": self.cfg.query_prefix,
            "document_prefix": self.cfg.document_prefix,
        }
