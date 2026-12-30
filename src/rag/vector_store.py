"""FAISS vector store with persisted metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import faiss
import numpy as np

from .utils import now_iso


class FaissVectorStore:
    def __init__(self, index: faiss.Index, chunks: list[dict[str, Any]]):
        self.index = index
        self.chunks = chunks

    @classmethod
    def build(cls, vectors: np.ndarray, chunks: list[dict[str, Any]]) -> "FaissVectorStore":
        if len(vectors) != len(chunks):
            raise ValueError("Embedding and chunk counts differ")
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors.astype(np.float32))
        return cls(index, chunks)

    def search(self, query_vector: np.ndarray, k: int) -> list[dict[str, Any]]:
        scores, indices = self.index.search(
            query_vector.astype(np.float32).reshape(1, -1), min(k, len(self.chunks))
        )
        hits: list[dict[str, Any]] = []
        for rank, (score, idx) in enumerate(zip(scores[0], indices[0]), start=1):
            if idx < 0:
                continue
            chunk = self.chunks[int(idx)]
            hits.append(
                {
                    "rank": rank,
                    "score": float(score),
                    "chunk_id": chunk["chunk_id"],
                    "doc_id": chunk["doc_id"],
                    "doc_title": chunk["doc_title"],
                    "category": chunk["category"],
                    "language": chunk["language"],
                    "text": chunk["text"],
                    "metadata": chunk.get("metadata", {}),
                }
            )
        return hits

    def save(self, directory: str | Path, info: dict[str, Any]) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(directory / "index.faiss"))
        with open(directory / "chunks.jsonl", "w", encoding="utf-8") as f:
            for chunk in self.chunks:
                f.write(json.dumps(chunk, ensure_ascii=False) + "\n")
        manifest = {
            "created_at": now_iso(),
            "num_vectors": int(self.index.ntotal),
            "dimension": int(self.index.d),
            "metric": "inner_product_on_normalized_vectors (cosine)",
            **info,
        }
        with open(directory / "manifest.json", "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
            f.write("\n")

    @classmethod
    def load(cls, directory: str | Path) -> "FaissVectorStore":
        directory = Path(directory)
        index = faiss.read_index(str(directory / "index.faiss"))
        chunks: list[dict[str, Any]] = []
        with open(directory / "chunks.jsonl", "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    chunks.append(json.loads(line))
        if index.ntotal != len(chunks):
            raise ValueError("FAISS index and chunk metadata are out of sync")
        return cls(index, chunks)

    @staticmethod
    def load_manifest(directory: str | Path) -> dict[str, Any]:
        with open(Path(directory) / "manifest.json", "r", encoding="utf-8") as f:
            return json.load(f)
