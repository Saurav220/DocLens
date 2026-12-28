# Make pipeline stages independently testable

Implement chunking, retrieval, ranking and prompt construction as explicit Python modules with specialized libraries. Owning the orchestration adds integration work but lets us isolate the effect of each stage against the baseline.
