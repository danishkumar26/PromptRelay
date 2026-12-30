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
| Primary | 112.02 | 142.75 ms | 157.91 ms |
| Fallback | 102.77 | 153.09 ms | 176.26 ms |
| Stream | 101.36 | 178.63 ms | 238.80 ms |

These results use batched token accounting writes. An earlier run without batching measured p95 latencies of 357.17, 335.70 and 329.81 ms respectively. Separate primary runs at concurrency 1 and 4 measured p95 of 93.30 and 90.06 ms. These are single-run observations. Repeat on the intended deployment hardware before setting capacity limits.

The proposed 50 ms p95 overhead target remains unmet at this concurrency. Investigate accounting contention and measure lower concurrency and alternative storage before a production release.

## Local HTTP validation

Run `python benchmarks/http_local.py --requests 1000 --concurrency 16 --mode fallback` to start separate local gateway and mock provider processes. Choose `primary`, `fallback` or `stream`. The harness verifies response counts and reconciled token totals, then stops both processes.

The in-process benchmark also checks accounting totals. See `RELEASE.md` for the latest sustained and HTTP results. Neither benchmark measures real model latency.
