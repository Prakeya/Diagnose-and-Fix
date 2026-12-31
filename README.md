
# Diagnose-and-Fix

**A diagnostic and repair layer for multilingual RAG: find where an AI assistant gets facts wrong, understand why, fix it, and measure the difference.**

`GHCI 27 Hackathon` · `PS3: Break the Machine` · `Status: working prototype, in progress`

## The problem

A RAG assistant can retrieve the right document and still give the wrong answer, such as turning "24 months" into "24 years". It happens more in some languages than others, and English-only testing misses it.

We test one product-support assistant in **English, Hindi, Tamil, Telugu, Kannada, Hinglish and Tanglish**.

## Results

Live benchmark: 120 adversarial cases × 4 configurations = 480 runs, on CPU, with no paid APIs.

| Configuration | Accuracy | Answered when it should have declined | Wrongly declined |
|---|---:|---:|---:|
| A: Baseline RAG | 62.5% | 33.3% | 0.0% |
| B: Support check | 69.2% | 18.5% | 33.3% |
| C: Context-aware check | 72.5% | 3.7% | 39.4% |
| **D: Check + repair** | **94.2%** | **3.7%** | **0.0%** |

Blocking bad answers alone (B, C) makes the assistant refuse too often. **Repairing them (D) raises accuracy without that cost.**

| Language | Baseline | With repair |
|---|---:|---:|
| Kannada | 23.5% | 88.2% |
| Tamil | 38.9% | 94.4% |
| Telugu | 52.9% | 82.4% |
| Hinglish | 58.8% | 94.1% |
| Hindi | 82.4% | 100% |
| Tanglish | 88.2% | 100% |
| English | 94.1% | 100% |

On the 90 held-out cases alone, accuracy went from 61.1% to 94.4%. See [Limitations](#limitations) for how to read these numbers.

## How it works

```mermaid
flowchart LR
    Q[Question] --> R[Retrieve<br/>BGE-M3 + FAISS]
    R --> G[Generate<br/>Qwen3-4B]
    G --> V{Verify}
    V -->|Supported| A[Answer with citation]
    V -->|Wrong| F[Repair from source data]
    V -->|Not in data| N[Decline]
    F --> A
```

- **Verify:** rules check facts, units, entities, negation and answer language. A local LLM is consulted only for unclear cases.
- **Repair:** wrong values are corrected from the retrieved source. If the fact isn't there, the assistant declines.
- **Diagnose:** failed questions are replayed with only the correct documents, to separate "distracted by extra context" from "the model got it wrong".

## What makes it different

- **It fixes, not just flags.** Every fix is measured against the same baseline.
- **Fair comparison.** Frozen test sets with SHA-256 hashes, fixed seed, temperature 0.
- **Runs locally.** Open models on a CPU, so no data leaves the machine.
- **Traceable.** Raw answers, retrieved documents, verdicts and repair decisions are stored for every run.

## Current status

| Component | Status |
|---|---|
| RAG pipeline, verifier, repair | ✅ Done |
| Adversarial suite (30 dev + 90 held-out) and benchmarks | ✅ Done |
| Automated tests | ✅ 106 passing |
| Backend: comparison, fixes, diagnosis, report APIs | ✅ Built |
| Web app: Fix and Report screens | ✅ Built |
| Web app: Test and Diagnose screens | 🚧 In progress |
| Live query and run APIs | 🚧 Planned |

## Tech stack

**AI:** Qwen3-4B (llama.cpp), BGE-M3, FAISS
**Backend:** Python, FastAPI, PostgreSQL
**Frontend:** React, TypeScript, Vite, Tailwind CSS, Recharts
**Tooling:** Docker Compose, pytest

## Run it

**Web app** (shows stored benchmark results, no model download needed):

```bash
docker compose up --build
```

Open `http://localhost:5173`. API docs are at `http://localhost:8000/docs`.

**Tests** (Python 3.10+):

```bash
pip install -r requirements.txt -r backend/requirements.txt
PYTHONPATH=src:. pytest tests backend/tests
```

**Live model inference** needs the model files first: `python scripts/download_models.py`. Expect it to be slow on CPU.

## Project structure

```
src/         RAG pipeline, verifier, repair
backend/     FastAPI service
frontend/    React web app
data/        Documents and test cases
scripts/     Benchmarks and evaluation
artifacts/   Stored results
docs/        API contract, design notes, verification reports
```

## Limitations

- The knowledge base is small (30 documents), so these results don't show performance at scale.
- Repair relies on structured product data and may not carry over to free-form documents.
- Repair rules were refined after replaying held-out cases, so held-out scores are not a fully blind test.
- Translated test questions are template-based and still need native-speaker review.

## Next steps

- Finish the Test and Diagnose screens and live query API.
- Test on a fresh, unseen set reviewed by native speakers.
- Extend to larger and less structured documents.
