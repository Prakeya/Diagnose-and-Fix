"""Build the FAISS index from the document collection."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rag.chunking import chunk_corpus, load_documents  # noqa: E402
from rag.config import (  # noqa: E402
    DOCUMENTS_PATH,
    INDEX_DIR,
    ChunkingConfig,
    EmbeddingConfig,
)
from rag.embeddings import MultilingualEmbedder  # noqa: E402
from rag.utils import now_iso, sha256_file, write_json  # noqa: E402
from rag.vector_store import FaissVectorStore  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", default=str(DOCUMENTS_PATH))
    parser.add_argument("--index-dir", default=str(INDEX_DIR))
    parser.add_argument("--chunk-size", type=int, default=ChunkingConfig().chunk_size_chars)
    parser.add_argument("--overlap-sentences", type=int, default=ChunkingConfig().overlap_sentences)
    args = parser.parse_args()

    start = time.perf_counter()
    emb_cfg = EmbeddingConfig()
    chunk_cfg = ChunkingConfig(
        chunk_size_chars=args.chunk_size,
        overlap_sentences=args.overlap_sentences,
    )

    docs = load_documents(args.documents)
    chunks = chunk_corpus(docs, chunk_cfg)
    chunk_ids = [c["chunk_id"] for c in chunks]
    if len(chunk_ids) != len(set(chunk_ids)):
        raise ValueError("Duplicate chunk ids generated")
    print(f"Loaded {len(docs)} documents -> {len(chunks)} chunks")
    print("Chunks per document:", _chunks_per_doc(chunks))

    embedder = MultilingualEmbedder(emb_cfg)
    vectors, embed_seconds = embedder.encode_documents([c["text"] for c in chunks])
    print(f"Embedded {len(chunks)} chunks in {embed_seconds:.1f}s; shape={vectors.shape}")

    store = FaissVectorStore.build(vectors, chunks)
    build_info = {
        "built_at": now_iso(),
        "documents_file": str(Path(args.documents).resolve()),
        "documents_sha256": sha256_file(args.documents),
        "num_documents": len(docs),
        "num_chunks": len(chunks),
        "chunking": chunk_cfg.to_dict(),
        "embedding": {**embedder.info(), "embedding_seconds": round(embed_seconds, 2)},
        "build_total_seconds": round(time.perf_counter() - start, 2),
    }
    store.save(args.index_dir, build_info)
    write_json(Path(args.index_dir) / "build_log.json", build_info)

    print(f"Saved FAISS index to {args.index_dir}")
    print(json.dumps(build_info, ensure_ascii=False, indent=2))


def _chunks_per_doc(chunks: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for chunk in chunks:
        counts[chunk["doc_id"]] = counts.get(chunk["doc_id"], 0) + 1
    return counts


if __name__ == "__main__":
    main()
