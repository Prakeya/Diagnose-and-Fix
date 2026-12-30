"""Download the exact embedding model and GGUF generator used by the baseline."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("HF_XET_HIGH_PERFORMANCE", "1")

from huggingface_hub import hf_hub_download, snapshot_download  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "models"


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    embed_dir = MODELS_DIR / "bge-m3"
    print(f"Downloading BAAI/bge-m3 to {embed_dir} ...")
    snapshot_download(
        "BAAI/bge-m3",
        local_dir=str(embed_dir),
        allow_patterns=[
            "*.json", "*.model", "*.txt", "*.py", "pytorch_model.bin",
        ],
    )
    print("bge-m3 ready")

    llm_dir = MODELS_DIR / "llm"
    print(f"Downloading Qwen3-4B-Instruct-2507 Q4_K_M to {llm_dir} ...")
    hf_hub_download(
        "unsloth/Qwen3-4B-Instruct-2507-GGUF",
        "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        local_dir=str(llm_dir),
    )
    print("Qwen3-4B-Instruct-2507 ready")

    for path in sorted(MODELS_DIR.rglob("*")):
        if path.is_file() and path.stat().st_size > 1_000_000:
            print(f"{path.stat().st_size / 1e9:.2f} GB  {path}")


if __name__ == "__main__":
    main()
