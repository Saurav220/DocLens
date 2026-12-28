# Product requirements

A reader working with private English documents needs to answer a question and verify each claim without losing their place in a conversation. The first release must work locally without a paid subscription.

## Phase 6 MVP

| Reader action | Acceptance example |
| --- | --- |
| Sign in and upload files | A second account cannot list, search, download or cite the first account’s files. |
| Add a PDF, DOCX, Markdown or TXT file | Processing status advances to Ready or explains a failure and offers a retry. Renaming identical content does not create another document. |
| Select a document and ask a question | Only its active version supplies evidence. A missing selection triggers a warning and never broadens search. |
| Verify an answer | Each factual claim links to a supporting passage in the cited version. Unsupported questions receive an explicit refusal. |
| Ask a follow-up | The conversation retains its scope. The reader can return to a saved chat or choose a temporary one. |
| Replace or delete a source | Old citations still open after replacement. Deletion disables those links while preserving saved answer text. |

The MVP uses vector retrieval. The final V4 configuration also rewrites follow-up questions to carry forward the subject of the previous turn.

## Local v1.0

Complete the [workspace experience](SPEC.md#workspace-and-navigation), including accessible mobile navigation, onboarding, answer controls and source inspection. Add hybrid retrieval, reranking, query rewriting, optional consent-based cloud inference, evaluation dashboards and operational recovery. If evidence conflicts, identify the disagreement and cite both sources. Demonstrate the [quality targets](EVALUATION.md) on held-out data.

## Boundaries

Defer scanned files and OCR, multilingual retrieval, voice, autonomous agents, shared workspaces, native mobile apps, fine-tuning, Kubernetes and enterprise SSO beyond v1.0. Responsive mobile web remains in scope. Google and GitHub sign-in and MFA are deferred beyond the MVP. A hosted demo is optional after local release.
