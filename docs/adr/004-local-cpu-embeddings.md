# ADR-004: Small local embedding model on CPU

Date: 2026-12-13
Status: Accepted

## Context

Matching jobs to the resume needs embeddings. Budget is Rs 0 and the laptop has no usable GPU.

## Decision

Use a small sentence-transformer model (name in config, default `sentence-transformers/all-MiniLM-L6-v2`, about 90 MB) on CPU, run through the `fastembed` library (ONNX runtime) instead of PyTorch. PyTorch plus its helpers is about 350 MB to install; fastembed is about 30 MB and gives the same vectors for this model. The dependency is added in Phase 2, when matching is built. It is downloaded once into `data/models/` and loaded only when first needed. All code depends on an `Embedder` protocol. Tests use a deterministic fake embedder and never download the model.

## Consequences

No cost and no data leaves the machine. First run needs a one-time download. Quality is good enough when combined with keyword matching.
