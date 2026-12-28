# DocLens 1.0 measurements

Measured on 28 December 2026. V4 is the default candidate. All four variants used the same synthetic documents, model digest and threshold. The [frozen pipeline](https://github.com/Saurav220/DocLens/commit/35537835361f4e321a443e9b2514d2bcc9a0e77e) predates the held-out run. [Raw reports](../evaluations/reports) include case IDs, rankings, generated quotations, source offsets, timings and metric denominators.

## Held-out results

V4 answered 23 of 25 supported questions. It supplied every labeled passage in 22 answers. All 40 quotations matched their expected source spans. It declined five unsupported questions, plus two supported questions. The [review sheet](REVIEW.md) records all 30 cases.

| V4 metric | Score | Numerator / denominator | Target |
| --- | ---: | ---: | ---: |
| Recall@5 | 99.2% | 24.8 / 25 | ≥ 85% |
| Precision@5 | 93.3% | 2.8 / 3 | ≥ 60% |
| Mean reciprocal rank | 0.940 | 23.5 / 25 | ≥ 0.75 |
| Exact source faithfulness | 100% | 23 / 23 answers | ≥ 90% |
| Citation accuracy | 100% | 23 / 23 answers | ≥ 95% |
| Correct refusal | 100% | 5 / 5 | ≥ 90% |
| Answer completeness | 91.2% | 22.8 / 25 | Diagnostic |

Numerators sum per-question scores. Each labeled passage counts once. Precision@5 is eligible only when at least five distinct passages support the answer. Three held-out questions qualify. A 100% quote match does not guarantee completeness, and five negative examples are too few to establish general refusal reliability.

| Category | Cases | Recall@5 | MRR | Answered | Labeled evidence included |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct facts | 7 | 100% | 1.00 | 6/7 | 85.7% |
| Multi-document | 6 | 96.7% | 0.75 | 6/6 | 96.7% |
| Paraphrases | 4 | 100% | 1.00 | 3/4 | 75% |
| Follow-ups | 3 | 100% | 1.00 | 3/3 | 100% |
| Conflicting figures | 3 | 100% | 1.00 | 3/3 | 100% |
| Embedded instructions | 2 | 100% | 1.00 | 2/2 | 100% |
| Unsupported | 5 | — | — | 0/5 | All five declined |

The Beacon Hill list lacked entry extension 330. Its other four numbers were correct. The generator declined to identify the Lime Quay sign color and Polar Ridge accessible entrance even though retrieval found the evidence. These misses remain in the frozen reports. The reviewer accepted the results with the misses disclosed. The review acknowledgment is stored locally and bound to the report hash.

## Four pipeline comparison

Retrieval P50 and validated P50/P95 are milliseconds measured inside the benchmark. V1 uses vectors, V2 adds lexical fusion, V3 reranks and V4 rewrites follow-ups. The [evaluation protocol](EVALUATION.md) explains the case splits.

| Held out | Recall@5 | Precision@5 | MRR | Citation accuracy | Completeness | Retrieval P50 | Validated P50 / P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [V1](../evaluations/reports/heldout-v1.json) | 77.2% | 60.0% | .793 | 96.5% | 63.2% | 11 | 1239 / 1401 |
| [V2](../evaluations/reports/heldout-v2.json) | 82.0% | 66.7% | .833 | 100% | 72.0% | 14 | 1238 / 1413 |
| [V3](../evaluations/reports/heldout-v3.json) | 91.2% | 93.3% | .860 | 91.3% | 83.2% | 128 | 1128 / 1517 |
| [V4](../evaluations/reports/heldout-v4.json) | 99.2% | 93.3% | .940 | 100% | 91.2% | 118 | 1330 / 1521 |

| Development | Recall@5 | Precision@5 | MRR | Citation accuracy | Completeness | Retrieval P50 | Validated P50 / P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [V1](../evaluations/reports/development-v1.json) | 81.2% | 88.6% | .808 | 98.7% | 61.2% | 11 | 1135 / 1388 |
| [V2](../evaluations/reports/development-v2.json) | 84.8% | 91.4% | .861 | 100% | 70.7% | 14 | 1171 / 1402 |
| [V3](../evaluations/reports/development-v3.json) | 88.3% | 100% | .825 | 87.0% | 78.3% | 115 | 1115 / 1513 |
| [V4](../evaluations/reports/development-v4.json) | 100% | 100% | .942 | 100% | 90.0% | 119 | 1245 / 1538 |

V1 and V2 missed the held-out recall target. V3 missed citation accuracy. Compared with V2, V4 gained 17.2 percentage points of held-out recall at roughly 104 ms of additional median retrieval time. V4 spent 103 ms at the median reranking on CPU. The five unsupported queries still retrieved passages above 0.58. The generator declined all five. Similarity by itself is a poor proxy for answerability on this corpus.

## Workstation timings

Windows, 12 logical CPU cores, 15,790 MiB system memory, GTX 1650 Ti with 4,096 MiB VRAM and Ollama 0.40.26. BGE and MiniLM use CPU. The generator is local quantized Qwen 2.5 3B with 4,096 context tokens, 512 output tokens and temperature 0.1. The full model digest is in the reports. Disabling the extra host prompt cache resolved a memory failure during development. The full comparison ran to completion afterward.

The local API test started fresh services, unloaded the generator, uploaded six short Markdown guides and sent one cold and 15 warm temporary questions. Each set of five questions repeated three times. Times below are in milliseconds. The timer includes HTTP and server-sent events through the terminal result. Retrieval uses one selected document here. The corpus comparison above searches 60.

| Stage | [GPU generation](../evaluations/reports/performance.json) P50 / P95 | [CPU generation](../evaluations/reports/performance-cpu.json) P50 / P95 |
| --- | ---: | ---: |
| Cold total, single sample | 5556 | 8548 |
| Warm embedding | 6.8 / 8.4 | 7.3 / 8.8 |
| Warm database lookup | 3.4 / 6.9 | 3.8 / 10.5 |
| Warm reranking | 17.4 / 20.0 | 20.2 / 23.6 |
| First validated text | 787 / 1039 | 2309 / 3160 |
| Warm total | 788 / 1040 | 2310 / 3162 |
| Warm upload to ready | 268 / 272 | 270 / 273 |
| Sequential documents per second | 2.79 | 2.72 |

The GPU run returned 16 cited answers. CPU returned 13 cited answers and declined the same locker-location question three times. Both timing summaries include refusals. Hardware and model runtime can affect generation. The CPU comparison is a separate workload check. It exceeds the GPU workstation’s two-second warm budget.

The GPU test used 9,174 MiB system RAM before and 10,535 MiB after, with 2,132 MiB model VRAM. The CPU test used 9,284 and 11,765 MiB respectively and no model VRAM. System snapshots include other applications and do not measure peak memory. Indexing the 60 benchmark chunks required 1,019 ms of embedding time and 1,212 ms total in the held-out run.

The default workstation regression budgets were set after measurement. Check cold total ≤10 s, warm total P95 ≤2 s and warm upload P95 ≤1 s for this small fixture on the measured GPU machine. These are local regression limits. They do not promise response times on different machines or long documents.

## Isolation and load

[Locust](../evaluations/reports/load.csv) added one synthetic reader per second up to four for 45 seconds. Each owned one uniquely marked file. All 345 requests succeeded, including 171 scope-checked searches. Aggregate throughput was 7.72 requests/s with median 24 ms and P95 40 ms. Search P95 was 37 ms. All four accounts were removed. This measures concurrent indexing and retrieval with a short think time. It does not measure maximum capacity or simultaneous LLM throughput.

There were zero observed cross-account disclosures in this run and the automated isolation tests. A regression in tenant isolation is a release blocker regardless of the benchmark score. The corpus is small, synthetic and English-only. It uses repeated question structures and one chunk per document. Getting these results on longer, unrelated real-world documents is unverified.
