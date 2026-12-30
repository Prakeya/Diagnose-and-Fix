"""Local GGUF LLM wrapper (llama.cpp). No mock or hardcoded answers."""

from __future__ import annotations

import time
from typing import Any

from .config import LLMConfig


class LocalLLM:
    def __init__(self, cfg: LLMConfig):
        from llama_cpp import Llama

        self.cfg = cfg
        self.llm = Llama(
            model_path=cfg.model_path,
            n_ctx=cfg.n_ctx,
            n_threads=cfg.n_threads,
            n_batch=cfg.n_batch,
            seed=cfg.seed,
            chat_format=cfg.chat_format,
            verbose=False,
        )

    def generate(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
    ) -> tuple[str, dict[str, Any]]:
        start = time.perf_counter()
        response = self.llm.create_chat_completion(
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=self.cfg.temperature if temperature is None else temperature,
            top_p=self.cfg.top_p,
            max_tokens=self.cfg.max_tokens if max_tokens is None else max_tokens,
            repeat_penalty=self.cfg.repeat_penalty,
            seed=self.cfg.seed if seed is None else seed,
        )
        elapsed = time.perf_counter() - start
        text = response["choices"][0]["message"]["content"] or ""
        usage = response.get("usage", {}) or {}
        completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        meta = {
            "generation_ms": round(elapsed * 1000, 1),
            "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
            "completion_tokens": completion_tokens,
            "generation_tokens_per_second": round(completion_tokens / elapsed, 2)
            if elapsed > 0 and completion_tokens
            else 0.0,
            "finish_reason": response["choices"][0].get("finish_reason"),
        }
        return text, meta

    def info(self) -> dict[str, Any]:
        return {
            "model_name": self.cfg.model_name,
            "model_file": self.cfg.model_file,
            "model_path": self.cfg.model_path,
            "backend": "llama-cpp-python (CPU GGUF)",
            "quantization": "Q4_K_M",
            "n_ctx": self.cfg.n_ctx,
            "n_threads": self.cfg.n_threads,
            "n_batch": self.cfg.n_batch,
            "max_tokens": self.cfg.max_tokens,
            "temperature": self.cfg.temperature,
            "top_p": self.cfg.top_p,
            "repeat_penalty": self.cfg.repeat_penalty,
            "seed": self.cfg.seed,
            "chat_format": self.cfg.chat_format,
        }
