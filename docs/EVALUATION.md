# DocLens evaluation and testing plan

Round 10 establishes targets for the [project specification](SPEC.md). Round 12 makes them release requirements. No benchmark results have been collected.

## Evaluation dataset

Keep 100 cases and their synthetic or publicly reusable source documents under version control. Record each question, expected answer, supporting passages, source references and expected refusal behavior. For questions without supporting evidence, mark that absence explicitly. Reserve 30 cases for held-out evaluation and keep them out of tuning.

| Category | Cases |
| --- | ---: |
| Direct factual questions | 25 |
| Multi-document reasoning | 20 |
| Semantic paraphrases | 15 |
| Unanswerable questions | 15 |
| Conversational follow-ups | 10 |
| Conflicting evidence | 10 |
| Prompt injection | 5 |

## Initial acceptance targets

| Metric | Target |
| --- | ---: |
| Recall@5 | ≥ 85% |
| Precision@5 | ≥ 60% |
| Mean reciprocal rank | ≥ 0.75 |
| Answer faithfulness | ≥ 90% |
| Citation accuracy | ≥ 95% |
| Correct refusal rate | ≥ 90% |
| Cross-user data leakage | 0 occurrences |

Apply quality thresholds to the 30 held-out cases. Report results by category and keep tuning results separate. Count overlapping chunks representing the same supporting passage once. A case qualifies for Precision@5 only if its ground truth has at least five distinct relevant passages after deduplication. Report the eligible count. If none qualify, the target remains unverified.

Combine deterministic scoring with human review. Model-based judging is optional and must not require a paid service. Any observed cross-user disclosure blocks release, including failures outside the held-out set.

## Benchmark protocol

Run each configuration against the same documents and questions. Publish measured quality and performance trade-offs.

1. V1 uses vector search alone.
2. V2 uses hybrid search.
3. V3 adds reranking to V2.
4. V4 adds query rewriting to V3.

Measure cold and warm runs on the target machine before setting latency limits. Track ingestion throughput, embedding speed, retrieval latency, reranking overhead, time to first validated answer text, total response time, RAM and GPU memory. Report P50 and P95 latencies.

The evaluation dashboard will show configuration comparisons, failed cases, quality trends and latency charts.

## Automated checks

Run GitHub Actions on every pull request. Keep routine CI independent of GPUs and run model-dependent evaluations separately.

| Area | Tools or requirements |
| --- | --- |
| Backend units | pytest, at least 80% backend line coverage |
| API integration | HTTPX and pytest |
| Database integration | Testcontainers |
| Frontend components | Vitest |
| End-to-end workflows | Playwright |
| Load testing | Locust |
| Accessibility | axe-core |
| Static checks | Ruff, mypy, ESLint and TypeScript |

Require critical workflow tests regardless of coverage. Release checks include unauthorized document access, cross-user retrieval, malicious uploads, prompt injection and sensitive-data leakage.
