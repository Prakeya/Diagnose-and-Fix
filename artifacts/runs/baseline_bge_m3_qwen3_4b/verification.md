# Verification — run `baseline_bge_m3_qwen3_4b`

Generated: 2026-12-12T07:07:48.486+00:00

| Check | Result | Evidence |
|---|---|---|
| all_50_benchmark_queries_have_answers | PASS | {'answers': 50, 'benchmark_queries': 50} |
| no_missing_qids | PASS | {'missing': []} |
| retrieved_ids_exist_in_collection | PASS | {'errors': [], 'retrieved_id_error_count': 0} |
| index_integrity | PASS | {'num_vectors': 61, 'chunk_records': 61, 'embedding_model': 'BAAI/bge-m3'} |
| real_llm_raw_output_logged | PASS | {'queries_with_raw_output': 50} |
| real_llm_token_usage_logged | PASS | {'mean_prompt_tokens': 1275.2} |
| full_prompts_logged | PASS | {'queries_with_prompt_sha': 50} |
| required_log_fields_present | PASS | {'required': ['generation', 'language_label', 'models', 'prompt', 'qid', 'query', 'retrieval', 'script', 'timestamp_utc', 'timings']} |
| abstention_observed_on_unanswerable | PASS | {'abstained': 7, 'unanswerable': 7, 'rate': 1.0} |
| all_7_language_varieties_ran | PASS | {'observed': ['en', 'hi', 'hi-Latn', 'kn', 'ta', 'ta-Latn', 'te']} |
| demo_has_one_query_per_language | PASS | {'demo_queries': 8, 'languages': ['en', 'hi', 'hi-Latn', 'kn', 'ta', 'ta-Latn', 'te']} |

Untested capabilities:
- Open-domain or long-document RAG
- Dialect/transliteration variants outside the 50-query benchmark
- OCR noise and adversarial prompt injection
- Frontier/API generator comparison
- Diagnosis, verification and repair modules (out of scope for this stage)
