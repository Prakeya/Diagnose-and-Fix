"""End-to-end retrieval-augmented generation pipeline."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from .config import (
    EmbeddingConfig,
    ExperimentConfig,
    LLMConfig,
    RetrievalConfig,
)
from .llm import LocalLLM
from .prompting import build_messages, parse_response
from .utils import now_iso, sha256_text

if TYPE_CHECKING:
    from .embeddings import MultilingualEmbedder
    from .vector_store import FaissVectorStore


class RAGPipeline:
    def __init__(
        self,
        store: FaissVectorStore,
        embedder: MultilingualEmbedder,
        llm: LocalLLM,
        retrieval_cfg: RetrievalConfig,
        index_manifest: dict[str, Any] | None = None,
    ):
        self.store = store
        self.embedder = embedder
        self.llm = llm
        self.retrieval_cfg = retrieval_cfg
        self.index_manifest = index_manifest or {}
        self.known_doc_ids = {chunk["doc_id"] for chunk in store.chunks}
        self.parent_text_by_doc: dict[str, str] = {}
        for chunk in store.chunks:
            self.parent_text_by_doc.setdefault(chunk["doc_id"], chunk["parent_text"])

    @classmethod
    def from_config(cls, cfg: ExperimentConfig, index_dir: str) -> "RAGPipeline":
        from .embeddings import MultilingualEmbedder
        from .vector_store import FaissVectorStore

        store = FaissVectorStore.load(index_dir)
        manifest = FaissVectorStore.load_manifest(index_dir)
        embedder = MultilingualEmbedder(cfg.embedding)
        llm = LocalLLM(cfg.llm)
        return cls(store, embedder, llm, cfg.retrieval, manifest)

    def retrieve(self, query: str) -> dict[str, Any]:
        query_vector, embed_seconds = self.embedder.encode_queries([query])
        start = time.perf_counter()
        chunk_hits = self.store.search(query_vector, self.retrieval_cfg.retrieve_chunk_k)
        search_seconds = time.perf_counter() - start

        doc_hits: list[dict[str, Any]] = []
        seen: set[str] = set()
        for hit in chunk_hits:
            if hit["doc_id"] in seen:
                continue
            seen.add(hit["doc_id"])
            doc_hits.append(hit)
            if len(doc_hits) >= self.retrieval_cfg.top_docs:
                break

        for rank, hit in enumerate(doc_hits, start=1):
            hit["doc_rank"] = rank
            if hit["doc_id"] not in self.known_doc_ids:
                raise ValueError(f"Retrieved unknown document id {hit['doc_id']}")

        context_docs = [
            {
                **hit,
                "text": self.parent_text_by_doc[hit["doc_id"]],
                "retrieved_chunk_text": hit["text"],
            }
            for hit in doc_hits[: self.retrieval_cfg.context_docs]
        ]

        return {
            "chunk_hits": chunk_hits,
            "doc_hits": doc_hits,
            "context_docs": context_docs,
            "context_expansion": "best-matching chunk selects a document; full document text is sent to the LLM",
            "timings": {
                "query_embedding_ms": round(embed_seconds * 1000, 1),
                "faiss_search_ms": round(search_seconds * 1000, 1),
            },
        }

    def answer(self, query: str, qid: str | None = None, **labels: Any) -> dict[str, Any]:
        start = time.perf_counter()
        retrieval = self.retrieve(query)
        context_docs = retrieval["context_docs"]
        system, user = build_messages(
            query,
            context_docs,
            language_label=labels.get("language_label"),
        )
        raw_text, gen_meta = self.llm.generate(system, user)
        parsed = parse_response(raw_text)

        retrieved_doc_ids = [h["doc_id"] for h in retrieval["doc_hits"]]
        context_doc_ids = [h["doc_id"] for h in context_docs]
        citations = list(dict.fromkeys(parsed["citations"]))
        valid_citations = [c for c in citations if c in context_doc_ids]
        citations_in_retrieval = [c for c in citations if c in retrieved_doc_ids]
        citations_exist = [c for c in citations if c in self.known_doc_ids]
        total_ms = round((time.perf_counter() - start) * 1000, 1)

        record: dict[str, Any] = {
            "qid": qid,
            "query": query,
            "language_label": labels.get("language_label"),
            "script": labels.get("script"),
            "timestamp_utc": now_iso(),
            "retrieval": {
                "retrieve_chunk_k": self.retrieval_cfg.retrieve_chunk_k,
                "top_docs": self.retrieval_cfg.top_docs,
                "context_docs": self.retrieval_cfg.context_docs,
                "chunk_hits": retrieval["chunk_hits"],
                "doc_hits": retrieval["doc_hits"],
                "context_doc_ids": context_doc_ids,
                "context_expansion": retrieval["context_expansion"],
            },
            "prompt": {
                "system": system,
                "user": user,
                "sha256": sha256_text(system + "\n\n" + user),
            },
            "generation": {
                "raw_response": raw_text,
                "parse_ok": parsed["parse_ok"],
                "answer": parsed["answer"],
                "abstain": parsed["abstain"],
                "reason": parsed["reason"],
                "citations": citations,
                "valid_citations": valid_citations,
                "citations_in_retrieval": citations_in_retrieval,
                "citations_exist": citations_exist,
            },
            "models": {
                "embedding": self.embedder.info(),
                "llm": self.llm.info(),
            },
            "timings": {
                **retrieval["timings"],
                "generation_ms": gen_meta["generation_ms"],
                "total_ms": total_ms,
                "prompt_tokens": gen_meta["prompt_tokens"],
                "completion_tokens": gen_meta["completion_tokens"],
                "generation_tokens_per_second": gen_meta[
                    "generation_tokens_per_second"
                ],
                "finish_reason": gen_meta["finish_reason"],
            },
        }
        return record

    def info(self) -> dict[str, Any]:
        return {
            "embedding": self.embedder.info(),
            "llm": self.llm.info(),
            "retrieval": self.retrieval_cfg.to_dict(),
            "index_manifest": self.index_manifest,
        }
