# Delivery roadmap

Build a demonstrable increment in each phase. Use test-driven development for critical backend workflows. Deliver each feature with its tests and documentation. The minimum viable product ends at Phase 6. The portfolio release requires Phase 10.

| Phase | Outcome | Reproducible demonstration |
| --- | --- | --- |
| 1 | Repository, infrastructure and CI | Start local services and show a passing health check and pull request checks |
| 2 | Identity and private storage | Sign in as two users and demonstrate denied cross-account access |
| 3 | Ingestion and revisions | Upload each format, retry a failure and show the original remains active during replacement |
| 4 | Vector baseline and labeled cases | Search selected documents and reproduce V1 scores on the tuning split |
| 5 | Grounded generation | Present a supported answer, a refusal and two conflicting sources through the API |
| 6 | Usable web MVP | Upload, ask a follow-up, open a highlighted citation and revisit a saved chat |
| 7 | Retrieval improvements | Compare V2, V3 and V4 on identical development questions and inspect rankings |
| 8 | Evaluation dashboard | Inspect a failed case and compare latency and quality across configurations |
| 9 | Security, performance and recovery | Demonstrate isolation, resource limits, failure recovery and a verified restore |
| 10 | Local v1.0 | Reproduce setup on a clean machine and publish the walkthrough and measured results |

## Completion rules

At every phase, pass automated tests, lint and type checks. Verify acceptance criteria, update documentation, resolve critical defects and record a repeatable demonstration. A phase demonstration can use an API or health endpoint before the web app exists.

For v1.0, additionally require all [quality targets](EVALUATION.md), security checks, backup restoration and clean-machine installation. Record misses and resolve them before release. Set latency limits only after local measurements. No dates or benchmark results are assumed.

See the [implementation checklist](TASKS.md) and [scope exclusions](PRD.md#boundaries).
