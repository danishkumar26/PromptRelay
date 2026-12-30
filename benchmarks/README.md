# Local performance benchmark

Run from the project root after installing `requirements.txt`.

```sh
python benchmarks/run.py --requests 500 --concurrency 16 --mode primary
python benchmarks/run.py --requests 500 --concurrency 16 --mode fallback
python benchmarks/run.py --requests 500 --concurrency 16 --mode stream
```

Use `--output result.json` to save a report. The command exits with a nonzero status if any response is not HTTP 200. Modes use an in-process ASGI client, a simulated provider, local request quotas and a temporary SQLite ledger. The benchmark includes gateway processing and accounting. It excludes real network and model latency, Redis, monetary pricing and trace export. Latencies are measured after a request acquires a concurrency slot. Results are not production capacity estimates.

## Initial measurement

One run on Windows 11 with Python 3.12.16 used 500 requests per mode at concurrency 16. All requests returned 200.

| Mode | Requests per second | p95 latency | p99 latency |
| --- | ---: | ---: | ---: |
| Primary | 96.66 | 357.17 ms | 685.10 ms |
| Fallback | 93.56 | 335.70 ms | 726.11 ms |
| Stream | 94.35 | 329.81 ms | 756.21 ms |

Before one-time SQLite initialization and indexing, the same run measured 36.67, 35.83 and 33.83 requests per second respectively. These are single-run observations. Repeat on the intended deployment hardware before setting capacity limits.

The proposed 50 ms p95 overhead target remains unmet at this concurrency. Investigate accounting contention and measure lower concurrency and alternative storage before a production release.
