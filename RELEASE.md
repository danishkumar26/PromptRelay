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

The GitHub Actions validation workflow runs the Redis integration test and Compose smoke checks. The NVIDIA test remains opt-in and incurs provider usage.
