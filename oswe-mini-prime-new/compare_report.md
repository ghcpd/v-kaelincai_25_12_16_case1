# Compare Report (Pre vs Post)

## Purpose
Summarize correctness diffs, latency p50/p95, errors/retries, rollout guidance.

## How to interpret
- `results_pre.json` vs `results_post.json` will contain pass/fail counts, latencies and retry metrics.

## Rollout guidance
- Start with shadow traffic (dual-write not recommended for side-effects unless routed through outbox)
- Run 1% traffic for 1 day, measure success rate > 99.9% and retry counts <= baseline
- Gradually increase to 10%/50%/100% with monitoring

