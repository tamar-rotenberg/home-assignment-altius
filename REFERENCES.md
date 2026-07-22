# Implementation References

Links to keep in mind while implementing each part of the app. These are about
**how to build the thing** (general patterns/techniques), not about the
business task itself.

## Building the crawler

- [Web Crawler — Hello Interview](https://www.hellointerview.com/learn/system-design/problem-breakdowns/web-crawler) — system-design breakdown of a web crawler (frontier, dedup, politeness, scaling).

## Frontend surface

- [Thinking in React — React docs](https://react.dev/learn/thinking-in-react) — official mental model for breaking a UI into components and data flow; applies to a document dashboard + chat panel regardless of final framework choice.
- [10 Guidelines for Designing AI Chatbots — NN/g](https://www.nngroup.com/articles/ai-chatbots-design-guidelines/) — evergreen UX guidance for a chat panel that queries a document corpus (capabilities, ambiguity handling, response formatting).
- [Dashboards: Making Charts and Graphs Easier to Understand — NN/g](https://www.nngroup.com/articles/dashboards-preattentive/) — reference on structuring an at-a-glance dashboard, relevant to a screen surfacing documents and their classification results.

## Grounded chat (RAG)

- [Introduction to RAG — Anthropic docs](https://platform.claude.com/docs/en/build-with-claude/rag) — official primer on the retrieve-then-generate pattern (chunking, embeddings, retrieval, generation) with Claude.
- [Contextual Retrieval — Anthropic Engineering](https://www.anthropic.com/news/contextual-retrieval) — technique for improving retrieval accuracy over naive chunk-based RAG, with implementation and cost notes.
- [Claude Citations — Anthropic docs](https://platform.claude.com/docs/en/build-with-claude/citations) — grounding Claude's answers in source documents with verifiable citations back to retrieved text.
- [RAG System Design Deep Dive — Hello Interview](https://www.hellointerview.com/learn/system-design/deep-dives/rag) — vendor-neutral breakdown of RAG architecture (chunking, vector stores, retrieval/re-ranking, pitfalls).

## Document classification

- [Classifying documents — Anthropic docs](https://platform.claude.com/docs/en/about-claude/use-case-guides/classification) — use-case guide for building LLM document/text classifiers with Claude (prompt structure, category design, evaluation).
- [Increase output consistency — Anthropic docs](https://platform.claude.com/docs/en/build-with-claude/increase-consistency) — getting structured, consistent outputs (e.g. label + confidence score) out of Claude reliably.
- [Confidence thresholds for human-in-the-loop review — Microsoft Azure Architecture Center](https://learn.microsoft.com/en-us/azure/architecture/guide/ai/confidence-thresholds) — vendor-neutral guidance on setting confidence thresholds and routing low-confidence outputs to human review.
