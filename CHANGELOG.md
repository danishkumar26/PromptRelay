# Changelog

## 0.1.0rc1

Initial release candidate for local evaluation.

### Included

- Text chat gateway with OpenAI, Anthropic, NVIDIA and Ollama adapters
- Ordered fallback for transient provider failures
- Monthly token and optional USD budget accounting
- Shared Redis request quotas and streaming usage reconciliation
- Prometheus metrics, OpenTelemetry traces and a Grafana dashboard
- Local Compose stack and repeatable simulated-provider benchmarks

### Known limitations

- Anthropic streaming is not implemented.
- SQLite accounting is intended for a shared local filesystem and does not support distributed deployments.
- Provider prices and token estimates may differ from billed usage.
- Live provider, Redis and Compose validation remain environment-dependent.
- The concurrent benchmark does not meet the proposed 50 ms p95 gateway overhead target.

### Performance work

- Token reservations and settlements are coalesced into durable SQLite transactions. Each reservation checks the budget against preceding operations in the transaction.
