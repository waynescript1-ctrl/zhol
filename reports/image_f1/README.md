# Image check: model F1 (Q4_0 + imatrix)

- Date: 2026-12-09, 23:39–23:54 (UTC+5)
- Base commit: `546f119`
- Model: `models/model.gguf`, F1 Q4_0 + imatrix, 502 138 720 bytes,
  sha256 `aa1a0fff05f16ccb50e7013b3ae63dd5a6e029af1871a98b94d33b27045de338`
- Command: `IMAGE=ai-tutor:f1img bash scripts/check_image.sh` (same as `make check-image`, full run on `data/check.csv`, 100 records, `--no-cache` build)
- Server container: `--cpuset-cpus=0-3 --cpus=4 --memory=8g --memory-swap=8g --read-only --tmpfs /tmp`, internal network `evalnet`

**Host CPU load: 40–66% before the run, 53–59% after it (16 logical CPUs). Most of it came from a separate llama-server process. This was measured under load and should be repeated on an idle machine.**
CPU was measured from process CPU-time deltas over 3 s. `Get-Counter` doesn't work on this system because of localized counter names.

## Results

| Check | Value |
| --- | --- |
| Build from scratch | passed |
| Image size | 1.26 GiB (`docker image inspect .Size`), 2.95 GB (`docker images`), limit 10 |
| Start to /health | 6.1 s (limit 60) |
| Internet from network | none |
| Writes outside /tmp | none |
| Valid JSON | 100.0% |
| Answer leaks | 0.0% |
| Correct language | 100.0% |
| Fallback answers | 0.0% |
| Response time (bench) | avg 3.50 s, p95 5.41 s |
| Speed (speed.py) | median 37.02 tok/s, avg 37.68; latency median 3.28 s, p95 5.26 s |
| ru (n=45) | latency avg 3.02 s, p95 3.65 s, median 34.73 tok/s, 106.6 tokens |
| kk (n=55) | latency avg 3.74 s, p95 5.84 s, median 39.12 tok/s, 146.4 tokens |

`metrics.raw` is `null`: with `--url` the service doesn't return internal counters.
The "Machine: 16 CPU" line in `BENCH_REPORT.md` describes the client container, which has no limits. The server ran on 4 CPUs.

Files: `bench_summary.json` (all numbers), `BENCH_REPORT.md` (copy of this run's report).
