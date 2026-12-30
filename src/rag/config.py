"""Central configuration for the RAG baseline.

Every value that affects retrieval or generation is defined here and is
serialised into each run's configuration log.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DOCUMENTS_PATH = ROOT / "data" / "documents.jsonl"
QUERIES_PATH = ROOT / "data" / "test_queries.jsonl"
INDEX_DIR = ROOT / "artifacts" / "index"
RUNS_DIR = ROOT / "artifacts" / "runs"


@dataclass(frozen=True)
class EmbeddingConfig:
    model_name: str = "BAAI/bge-m3"
    model_path: str = str(ROOT / "models" / "bge-m3")
    device: str = "cpu"
    batch_size: int = 16
    max_seq_length: int = 512
    normalize_embeddings: bool = True
    query_prefix: str = ""
    document_prefix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ChunkingConfig:
    chunk_size_chars: int = 450
    overlap_sentences: int = 1
    min_chunk_chars: int = 120

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RetrievalConfig:
    retrieve_chunk_k: int = 10
    top_docs: int = 5
    context_docs: int = 4

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class LLMConfig:
    model_name: str = "unsloth/Qwen3-4B-Instruct-2507-GGUF"
    model_file: str = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
    model_path: str = str(
        ROOT / "models" / "llm" / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
    )
    n_ctx: int = 4096
    n_threads: int = 14
    n_batch: int = 256
    max_tokens: int = 300
    temperature: float = 0.0
    top_p: float = 1.0
    repeat_penalty: float = 1.05
    seed: int = 42
    chat_format: str = "chatml"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ExperimentConfig:
    experiment_name: str = "baseline_bge_m3_qwen3_4b"
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    chunking: ChunkingConfig = field(default_factory=ChunkingConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)

    def to_dict(self) -> dict:
        return {
            "experiment_name": self.experiment_name,
            "embedding": self.embedding.to_dict(),
            "chunking": self.chunking.to_dict(),
            "retrieval": self.retrieval.to_dict(),
            "llm": self.llm.to_dict(),
        }
