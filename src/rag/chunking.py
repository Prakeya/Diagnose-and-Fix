"""Document loading and sentence-aware chunking."""

from __future__ import annotations

import re
from typing import Any

from .config import ChunkingConfig
from .utils import read_jsonl

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।॥])\s+")


def load_documents(path: str) -> list[dict[str, Any]]:
    docs = read_jsonl(path)
    seen: set[str] = set()
    for doc in docs:
        required = {"doc_id", "title", "category", "language", "text"}
        missing = required - set(doc)
        if missing:
            raise ValueError(f"Document {doc.get('doc_id')} missing fields: {missing}")
        if doc["doc_id"] in seen:
            raise ValueError(f"Duplicate document id: {doc['doc_id']}")
        seen.add(doc["doc_id"])
    return docs


def split_sentences(text: str) -> list[str]:
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
    return sentences or [text.strip()]


def _hard_split(sentence: str, limit: int) -> list[str]:
    if len(sentence) <= limit:
        return [sentence]
    return [sentence[i : i + limit] for i in range(0, len(sentence), limit)]


def chunk_document(doc: dict[str, Any], cfg: ChunkingConfig) -> list[dict[str, Any]]:
    """Chunk a document with sentence overlap.

    The title/doc-id header is prepended to every chunk so that every retrieved
    unit is self-identifying and citable.
    """
    header = (
        f"[{doc['doc_id']}] {doc['title']} "
        f"({doc['category']}, {doc['language']})\n"
    )
    body_limit = max(cfg.chunk_size_chars - len(header), 80)
    sentences: list[str] = []
    for sentence in split_sentences(doc["text"]):
        sentences.extend(_hard_split(sentence, body_limit))

    chunks: list[dict[str, Any]] = []
    current: list[str] = []
    i = 0
    while i < len(sentences):
        candidate = " ".join(current + [sentences[i]])
        if current and len(candidate) > body_limit:
            body = " ".join(current).strip()
            if len(body) >= cfg.min_chunk_chars or not chunks:
                chunks.append(_make_chunk(doc, header, body, len(chunks)))
            current = current[-cfg.overlap_sentences :] if cfg.overlap_sentences else []
            if current and sentences[i] in current:
                current = current[:-1]
            continue
        current.append(sentences[i])
        i += 1

    if current:
        body = " ".join(current).strip()
        if body:
            chunks.append(_make_chunk(doc, header, body, len(chunks)))
    return chunks


def _make_chunk(
    doc: dict[str, Any], header: str, body: str, index: int
) -> dict[str, Any]:
    return {
        "chunk_id": f"{doc['doc_id']}::c{index}",
        "doc_id": doc["doc_id"],
        "doc_title": doc["title"],
        "category": doc["category"],
        "language": doc["language"],
        "chunk_index": index,
        "text": header + body,
        "parent_text": header + doc["text"],
        "metadata": doc.get("metadata", {}),
    }


def chunk_corpus(
    docs: list[dict[str, Any]], cfg: ChunkingConfig
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for doc in docs:
        chunks.extend(chunk_document(doc, cfg))
    return chunks
