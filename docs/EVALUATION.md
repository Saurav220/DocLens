# DocLens evaluation and testing plan

The [recorded comparison](RESULTS.md) covers 400 runs across four variants, with separate [machine-readable reports](../evaluations/reports) and a [held-out review](REVIEW.md). Use the [reproduction commands](../evaluations/README.md) for new measurements.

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

## Acceptance targets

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

The dashboard separates bundled results from private development runs. Choose a split, metric, pipeline and category, then open a case to inspect ranks. The misses filter includes partial answers and inappropriate refusals. The packaged reports disclose the full numerator and eligible sample count for each metric and category.

## How to interpret the scores

The fixture set contains one short chunk per document. Retrieval compares an expected source and character range against the first five qualified chunks. Recall averages the fraction of labeled spans found per answerable case. MRR averages the reciprocal rank of the first match, with zero for a miss. Precision averages distinct matching ranks divided by five over eligible cases.

For a returned answer, faithfulness checks that each displayed quote exactly reproduces its recorded source range. Citation accuracy checks whether those ranges match the labeled evidence. These per-answer measures exclude refusals. Completeness scores the fraction of required passages included and gives a missed answer zero. Correct refusal is measured only for unsupported questions. The manual review covers meaning and completeness, which string matching alone cannot establish.

The development comparison used a 0.58 similarity threshold to retain multi-document evidence. Higher similarity is insufficient on its own to distinguish every unanswerable question. The default V4 generator makes a separate answerability decision. Do not tune against known held-out misses. A later tuning cycle should reserve a new test split.

## Threshold sensitivity

Replaying the top 15 candidates from each development report with different minimum cosine scores gives the following retrieval-only results. Keep the first five eligible chunks in order. Count a refusal here only when zero candidates remain. The generator is excluded from this calculation.

| Minimum cosine | V1 recall | V4 recall | Empty results on unsupported questions, both variants |
| --- | ---: | ---: | ---: |
| 0.50 | 81.2% | 100% | 0 / 10 |
| 0.58 | 81.2% | 100% | 0 / 10 |
| 0.60 | 81.2% | 99.3% | 0 / 10 |
| 0.65 | 78.2% | 95.7% | 0 / 10 |
| 0.70 | 68.8% | 86.3% | 8 / 10 |
| 0.75 | 42.8% | 54.5% | 10 / 10 |

Run `uv run python -m scripts.calibration` to reproduce these numbers without inference. This diagnostic only covers the saved candidates in the one-chunk-per-document corpus.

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
