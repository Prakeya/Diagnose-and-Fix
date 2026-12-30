# RAG Baseline Evaluation Report

- Run ID: `baseline_bge_m3_qwen3_4b`
- Generated: 2026-12-12T07:09:03.543+00:00
- Generator: **unsloth/Qwen3-4B-Instruct-2507-GGUF** (Qwen3-4B-Instruct-2507-Q4_K_M.gguf, Q4_K_M, llama.cpp on CPU)
- Embeddings: **BAAI/bge-m3** (1024-dim, cosine, max_seq_length=512)
- Vector store: FAISS IndexFlatIP; chunk size 450 chars; retrieve 10 chunks -> top 5 unique docs -> 4 docs in context
- Documents: 30; Queries: 50
- Dataset hashes: documents `51087f7280e183c1...`, queries `670b7c82df237dda...`
- Runtime: Python 3.11.18, torch 2.15.0+cpu, sentence-transformers 6.3.0, faiss 1.16.1, llama-cpp-python 0.3.38
- Evaluation rules: v1.1; run-time queries hash `670b7c82df237dda...`; final ground-truth hash `409eb918243ad861...`

> The run-time and final query-file hashes differ only because evaluation aliases/equivalence metadata were completed before scoring; all 50 query texts and language labels were verified identical to the run inputs.

## Headline metrics (observed, not projected)

| Metric | Value | Definition |
|---|---:|---|
| Recall@1 (doc) | 100.0% | gold doc in top-1 retrieved doc |
| Recall@3 (doc) | 100.0% | gold doc in top-3 retrieved docs |
| Recall@5 (doc) | 100.0% | gold doc in top-5 retrieved docs |
| MRR@5 | 1.000 | first relevant doc rank |
| Context recall | 100.0% | gold doc in context sent to LLM |
| Answer accuracy (answerable) | 86.0% | strict alias match over 43 answerable queries |
| Grounded accuracy (answerable) | 86.0% | correct answer + citations overlap gold docs |
| Unanswerable correct-abstention | 100.0% | 7/7 unanswerable queries |
| False abstention | 0.0% | 0/43 answerable queries |
| Unsupported-answer rate (of answered) | 0.0% | 0/43 answered queries with no valid context citation, or any answer to an unanswerable query |
| Wrong-context answer rate (all queries) | 6.0% | 3/50 incorrect, non-abstained answers where a designed distractor doc was retrieved |
| Wrong-context share of wrong answers | 50.0% | same numerator divided by non-abstained wrong answers |
| Citation relevance | 100.0% | answered answerable queries citing at least one gold document |
| Overall correct behavior | 88.0% | correct answerable answers + correct abstentions over all queries |
| Answer semantic similarity | 0.760 | mean bge-m3 cosine to gold over 43 answered answerable queries (supplementary) |

### Abstention confusion matrix

| | Answered | Abstained |
|---|---:|---:|
| Answerable | 43 | 0 |
| Unanswerable | 0 | 7 |

- Parse failures: 2.0% of queries (text fallback is logged per query).
- Abstain flag / abstain-phrase mismatch: 0 queries.
- Raw LLM response present for 100.0% of queries; all queries have prompt tokens: True; mean prompt/completion tokens: 1275/94.
- Timing: mean 28.1s, median 29.0s, p95 37.0s per query on CPU; mean 3.35 tok/s.

## Language-wise performance (observed)

| Language | n | n ans. | Answer acc. | Recall@5 | False abst. | Correct abst. | Unsupported | Wrong ctx | Semantic sim. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| en | 8 | 7 | 100.0% | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.788 |
| hi | 7 | 6 | 100.0% | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.750 |
| hi-Latn | 7 | 6 | 100.0% | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.762 |
| kn | 7 | 6 | 100.0% | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.775 |
| ta | 7 | 6 | 50.0% | 100.0% | 0.0% | 100.0% | 0.0% | 14.3% | 0.763 |
| ta-Latn | 7 | 6 | 66.7% | 100.0% | 0.0% | 100.0% | 0.0% | 28.6% | 0.654 |
| te | 7 | 6 | 83.3% | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.822 |

Each language has only 6–7 answerable queries (and one unanswerable query), so these per-language numbers are descriptive, not statistically precise.

## Question-type performance (observed)

| Type | n | Answer acc. | Recall@5 | Abstain rate | Unsupported | Wrong ctx |
|---|---:|---:|---:|---:|---:|---:|
| factual | 7 | 85.7% | 100.0% | 0.0% | 0.0% | 0.0% |
| multi_attribute | 1 | 100.0% | 100.0% | 0.0% | 0.0% | 0.0% |
| multi_doc | 3 | 33.3% | 100.0% | 0.0% | 0.0% | 33.3% |
| negation | 7 | 100.0% | 100.0% | 0.0% | 0.0% | 0.0% |
| numerical | 7 | 100.0% | 100.0% | 0.0% | 0.0% | 0.0% |
| polarity | 8 | 100.0% | 100.0% | 0.0% | 0.0% | 0.0% |
| unanswerable | 7 | n/a | n/a | 100.0% | n/a | 0.0% |
| wrong_entity | 10 | 70.0% | 100.0% | 0.0% | 0.0% | 20.0% |

## Failure cases

| QID | Lang | Type | Question | Gold | Predicted | Abstain | Top-5 retrieved |
|---|---|---|---|---|---|---|---|
| Q017 | te | wrong_entity | NimbusBook 14 ల్యాప్‌టాప్‌కు ఎన్ని సంవత్సరాల వారంటీ ఉంది? | 2 years | 24 సంవత్సరాల | False | DOC-E02, DOC-F04, DOC-F03, DOC-H01, DOC-F01 |
| Q030 | ta | factual | VoltEdge X200 ஸ்மார்ட்போனின் ரிட்டர்ன் காலம் எத்தனை நாட்கள்? | 9 days | 9 నెలల் | False | DOC-E01-TE, DOC-E01, DOC-E04, DOC-S02, DOC-P02 |
| Q031 | ta | wrong_entity | NimbusBook 14 லேப்டாப்பிற்கு எத்தனை ஆண்டு வாரண்டி உள்ளது? | 2 years | 24 ஆண்டுகள் | False | DOC-E02, DOC-F03, DOC-F04, DOC-F01, DOC-E05 |
| Q036 | ta | multi_doc | MistCool Air Cooler மற்றும் PixelView 32 மானிட்டரின் வாரண்டி தலா எத்தனை ஆண்டுகள்? | MistCool: 1 year; PixelView: 3 years | MistCool Air Cooler இன் வாரண்டி 12 ஆண்டுகள், மற்றும் PixelView 32 மானிட்டரின் வாரண்டி 36 ஆண்டுகள். | False | DOC-H01, DOC-E04, DOC-S02, DOC-F03, DOC-F04 |
| Q038 | ta-Latn | wrong_entity | NimbusBook 14 laptop ku evlo varusham warranty irukku? | 2 years | Yes | False | DOC-E02, DOC-F03, DOC-F04, DOC-C02, DOC-E01 |
| Q043 | ta-Latn | multi_doc | SleepWell mattress warranty evlo varusham? OakNest study desk warranty evlo varusham? | SleepWell: 10 years; OakNest: 1 year | Yes, both the SleepWell Ortho Mattress and OakNest Study Desk have a warranty of 12 months. | False | DOC-F01, DOC-F02, DOC-F03, DOC-F04, DOC-S02 |

## Retrieval checks

- Every retrieved document ID was validated against the document collection; retrieval raises an error on unknown IDs.
- Unknown-ID retrieval errors observed: 0; citations that do not exist in the corpus: 0.
- Relevant sets include both language variants when a translated twin exists. Citing either twin counts as citation-relevant.
- The generator saw at most the top 4 unique documents, while Recall@5 uses the top-5 retrieved documents.

## Known limitations

- Controlled benchmark: 30 short documents and 50 queries. Results do not establish open-domain multilingual RAG quality.
- Seven language varieties are tested with small samples; the KB itself has only four non-English documents (one each in Hindi, Tamil, Telugu, Kannada), so most non-English queries require cross-lingual retrieval into English documents.
- Answer accuracy uses a pre-declared strict alias match. Paraphrases outside the alias list and script/numeral variants not listed may be undercounted as wrong. Semantic similarity is reported only as a diagnostic, not as ground-truth accuracy.
- Accuracy is not judged by a second LLM. Human review of the per-query CSV is required before drawing broader conclusions.
- Generation uses a local 4B quantised model on CPU; a frontier API model would likely behave differently. No API model was tested in this run.
- Abstention is measured from the parsed JSON `abstain` field. Parse failures are visible in the logs and are handled by a text fallback.
- Wrong-context rate is operationalised with pre-declared distractor documents; it is not a complete audit of all possible wrong-context failures.
- Latency depends on CPU, thread count and hardware; it is not a deployment benchmark.

## Reproducibility

```bash
python scripts/build_dataset.py
python scripts/build_index.py
python scripts/run_queries.py --run-id baseline_bge_m3_qwen3_4b
python scripts/evaluate.py --run-id baseline_bge_m3_qwen3_4b --semantic
python scripts/demo_suite.py
```

Raw per-query traces, including the full prompt, retrieved text, scores, citations and timings, are in `/home/prakeya-shakthivel/Hackathon/hackathon/artifacts/runs/baseline_bge_m3_qwen3_4b/answers.jsonl`. Flattened per-query metrics are in `/home/prakeya-shakthivel/Hackathon/hackathon/artifacts/runs/baseline_bge_m3_qwen3_4b/per_query_results.csv`.
