# Release preparation

The current candidate is `0.1.0rc1`. It is intended for local evaluation.

## Candidate checks

1. Install dependencies and run `python -m pytest -q`.
2. Run the three modes described in `benchmarks/README.md` and retain the results.
3. Run the optional live Redis and NVIDIA tests in an environment with the corresponding configuration. The NVIDIA test incurs provider usage.
4. Start the Compose stack and verify gateway readiness, Prometheus scraping, Grafana panels and Jaeger traces.
5. Compare latency and throughput with the agreed deployment targets. Record any exceptions before promoting the candidate.

## Release status

Local automated tests and simulated-provider benchmarks have been run. Live integration and Compose validation are outstanding. The concurrent latency target remains open. Create a release tag after the release owner accepts these results.

The GitHub Actions validation workflow runs the Redis integration test and Compose smoke checks. Live provider tests remain opt-in and can incur provider usage.

## Validation results

Local tests passed 24 checks with 5 live checks skipped. YAML and dashboard JSON parsed successfully. GitHub Actions jobs remained queued at the last check, so live Redis and Compose results are unconfirmed. No provider credentials or Ollama instance were available locally.

The simulated ASGI run completed 3,000 requests per mode at concurrency 16. Primary, fallback and stream p95 were 83.91, 106.55 and 109.52 ms respectively. Each mode reconciled all 18,000 tokens.

Separate local HTTP processes completed 1,000 requests per mode at concurrency 16. Primary, fallback and stream p95 were 536.65, 666.00 and 489.80 ms respectively. All 3,000 requests succeeded and reconciled 18,000 tokens. The 50 ms target remains unmet. These measurements include the mock provider and local transport.

Keep the candidate at `0.1.0rc1` until deployment measurements and live checks meet the agreed acceptance criteria.
