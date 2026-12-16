# Workload-shift-aware hybrid cache eviction for Redis

Chew Kerzhen • SEG2102 • Individual research project

**Execution evidence** — [GitHub Actions run 49857408314](https://github.com/Carlsonchew/redis-adaptive-eviction/actions/runs/49857408314) passed 15 tests, five smoke configurations and 150 live runs on Ubuntu 24.04 with Redis 7.0.15 and Python 3.12.3. The benchmark processed 3 million warm-up and 15 million measured requests. See the [execution screenshot](evidence/live/49857408314-1/execution.png), [results screenshot](evidence/live/49857408314-1/report.png), [summary CSV](evidence/live/49857408314-1/summary.csv) and [raw evidence](evidence/live/49857408314-1/).

## Paired trace replay

For ten paired seeds (101–110) and a cache of 5,000 keys, full WSA-HCE incurred **56.7 more misses** than the fixed hybrid, on average, during requests 60,001–70,000. All ten differences were positive. The paired percentile bootstrap interval is [28.90, 86.90] additional misses (10,000 resamples of seed pairs, RNG seed 2102). This is an approximate interval across simulated traces, not a production forecast. No tuning was used to replace the original endpoint.

![Primary comparison](evidence/04_misses.png)

| Policy | Mean misses, first 10,000 after shift | Hit rate, 100,000 measured requests |
|---|---:|---:|
| ARC | 3,046.4 | 70.6254% |
| Resident LFU | 3,119.3 | 69.8994% |
| Fixed hybrid | 3,259.9 | 68.5243% |
| Monitored fixed | 3,259.9 | 68.5243% |
| Weight response only | 3,264.6 | 68.5232% |
| Decay response only | 3,306.9 | 67.9949% |
| WSA-HCE | 3,316.6 | 67.9833% |
| LRU | 3,494.7 | 66.4160% |
| Random | 3,872.3 | 62.5708% |

### Interpretation

- The primary endpoint worsened by 0.567 percentage points of miss rate. The full policy beat LRU and random under this condition but trailed the fixed hybrid, LFU and ARC. Different workloads could rank them differently.
- All ten full-policy runs registered an alarm at the first 1,000-request boundary after the abrupt shift. Fixed and full reached the common recovery target in exactly the same block for every seed (median 4,000 requests). Detecting the event and outperforming a simpler policy are separate questions.
- The decay-only penalty was 47.0 additional misses, versus 4.7 for weight-only. It is plausible that discounting every resident erased useful history for keys whose demand persisted. This comparison does not prove that mechanism.
- Stationary skewed demand caused 2.3 alarms per 100 eligible comparisons on average. Uniform demand produced no eligible comparisons. Blank false-alarm rates are undefined, not zero. In the post-scan return interval, full averaged 3,672.3 misses against 3,504.6 for fixed.
- The average full-minus-fixed difference was +176.3, +56.7, +0.4 and 0.0 at capacities 1,000, 5,000, 10,000 and 20,000. A large cache can experience little eviction pressure. A zero difference does not prove that two algorithms are identical.
- [Replay of resident sets](results/overlap.csv) verified all twenty primary hit-sequence digests. Additional misses averaged 24.7 in the first 5,000 post-change requests and 32.0 in the next 5,000. Mean resident Jaccard similarity declined from 0.915 to 0.900 across those intervals.
- **Post-hoc diagnostic.** Five of ten seeds had at least one alarm through request 60,000, including two at the boundary itself. Starting all branches from a common monitored fixed state at that point reduced the mean gap to +16.1. This suggests pre-existing differences mattered. It is an exploratory intervention, not a replacement for +56.7. See [matched states](results/matched_state.csv).

![Hit ratio by request block](evidence/05_recovery.png)
![Ten paired seeds](evidence/06_pairs.png)

## Quick verification

Run commands from this directory. Use CPython 3.11 or 3.12, without optimization flags. The simulator, analyses, live client and tests use only the standard library. The full evaluation ran on CPython 3.11.9 on Windows. Verification also ran on 3.12.14. Use python3 on Linux if needed.

    python -m unittest discover -s tests -v
    python verify.py
    python analyze.py

The first command covers policy logic and Redis protocol handling without a server. The second verifies the code fingerprints, regenerates one complete trace, replays all nine policies on it, and checks the ten paired differences. The third rebuilds all 100 trace hashes, checks the configuration matrix and creates aggregate CSVs. It does not rerun all policies.

## Reproduce the experiment

Use a fresh copy if preserving the supplied evidence. Simulation and analysis commands overwrite results in their working directory. The optional development run uses seeds 1–3. Its timing log is separate. Those seeds were used in correctness checks and the additional development matrix was run after the main evaluation, without changing parameters.

    python simulate.py --pilot --workers 4
    python simulate.py --workers 7
    python analyze.py
    python verify.py
    python overlap.py
    python diagnostics.py

Raw replay logs record 120,000 requests per configuration, with warm-up excluded from the 100 measured blocks. Across ten seeds and ten traces there are 900 core runs. Abrupt demand adds 270 secondary-capacity runs and 100 sensitivity runs. Total 1,270 runs, 152,400,000 replayed requests. Shared input traces are deliberately replayed, not 152 million independent observations. The clock times in the logs depend on scheduling. Compare decisions, counts and digests instead. Avoid --resume unless restoring an interrupted run with unchanged code and inputs.

### Protocol and data

1. [simulate.py](simulate.py) generates a seeded permutation of 100,000 IDs and harmonic rank probabilities. The main intervention swaps ranks 1–100 with 50,001–50,100 after 60,000 requests. Variants cover uniform, unchanged skew, partial shift, gradual migration, scan, burst, mixed, top-twenty reversal and half-window offset. Full input sequences are reproduced by trace(seed, kind). No external data is needed.
2. [policies.py](policies.py) implements the nine variants. WSA-HCE compares the top 20 repeated keys in adjacent 1,000-request windows. Jaccard distance at least 0.60 triggers recency weight 0.85 instead of 0.35 and count multiplier 0.25 instead of 0.95. The minimum score among 16 sampled residents loses. The array reuses a victim's slot. A key-to-slot map is unnecessary because sampling returns the slot index. LFU breaks ties by age. ARC uses fractional target adjustments following [Megiddo and Modha](https://www.usenix.org/conference/fast-03/arc-self-tuning-low-overhead-replacement-cache).
3. [analyze.py](analyze.py) uses the fixed policy's last ten pre-change blocks to set a common 95% target. Recovery requires three consecutive qualifying blocks. Missing recovery at end is censored. A blank delay means no qualifying alarm in the observation horizon or a non-detector policy. For gradual changes two separate horizons are recorded. The burst horizon stops before the return to ordinary demand.
4. [results/raw](results/raw) holds 100 JSON logs with trace hashes, 1,000-request hit counts, alarm events (request index, distance or null, alarm), decision digests and execution time. [runs.csv](results/runs.csv) indexes every run. [pairs.csv](results/pairs.csv) gives the six main and three component policies, differences and interactions. [curves.csv](results/curves.csv) gives abrupt hit rates and recovery fractions. [summary.csv](results/summary.csv) covers all default conditions. [sensitivity.csv](results/sensitivity.csv) lists one-factor alternatives for sampling, window size and threshold. Compare changed window sizes with care because W also defines the recency half-life and discount cadence.
5. [environment.json](results/environment.json) and [run.log](results/run.log) record the original invocation environment, source hashes and completion progress. Only synthetic identifiers are used.

## Execution evidence

The Windows benchmark application runs Python subprocesses, displays their actual output and captures its own window through Pillow. Each chart reads the measured CSVs. The corresponding output text is stored beside each command screenshot. The screenshots show a verification run and reanalysis of the saved matrix. The original full replay has a separate log.

- [15 automated checks](evidence/01_tests.png)
- [Seed 101 execution and hash verification](evidence/02_replay.png)
- [Aggregate analysis of the complete matrix](evidence/03_analysis.png)
- [Original run log](results/run.log) and [exploratory output](evidence/diagnostics.txt)

To regenerate screenshots on Windows with a desktop, Tk support and Pillow 12.1 or later, run the following after the simulator. The default output location is captures. The app captures only its own window. It does not synthesize terminal images.

    python -m pip install "Pillow>=12.1"
    python evidence_app.py

## Live Redis results

The table shows means over ten seeds for the abrupt workload. Hit rate and throughput cover all measured requests. Early misses cover the first 10,000 requests after the shift. The final column averages the ten per-run 99th percentiles.

| Policy | Hit rate | Early misses | Requests/s | p99 (µs) |
|---|---:|---:|---:|---:|
| Fixed hybrid | 68.5243% | 3259.9 | 19120 | 114.38 |
| Monitoring only | 68.5243% | 3259.9 | 18743 | 116.06 |
| Full WSA-HCE | 67.9833% | 3316.6 | 18616 | 115.88 |
| Redis allkeys-lru | 63.7578% | 3765.9 | 27024 | 61.88 |
| Redis allkeys-lfu | 69.3029% | 3200.5 | 28019 | 61.23 |

Native LFU had the highest mean hit rate and throughput in all three workloads. The fixed hybrid beat the adaptive hybrid on the primary endpoint. The 90 client-managed runs matched the replay on the same traces, so they provide implementation validation without increasing the independent sample size. The native policies managed roughly 4,887 keys under a byte limit. The Python clients held 5,000 keys and issued extra commands. Both differences affect interpretation of the deployment comparison. Timings vary with hardware and load.

![Redis benchmark report](evidence/live/49857408314-1/report.png)

## Verify the archived measurements

From a clean checkout, run the audit with Python before generating fresh results. It checks the archived data against the replay and summary files without starting Redis.

    python audit_live.py evidence/live/49857408314-1

## Reproduce the server experiment

In an isolated Linux environment with Redis Server 7 or newer available on PATH and CPython 3.11 or 3.12, run the following commands. On Ubuntu 24.04 the package is redis-server. The script creates its own temporary socket-only instances. It does not connect to an existing database or use an external service.

    python3 live.py --smoke
    python3 live.py
    python3 live_report.py

The smoke stage runs five configurations on development seed 1. The main stage starts a clean server per run for 150 runs (ten seeds, three workloads and five configurations). Output folders must be new. Keep incomplete logs if a run fails. Archive the output directory before retrying. Expect an extended runtime because the client performs sequential socket operations. Protocol tests alone do not establish live compatibility.

The runner uses a limited Redis ACL, single-key reads, constant-width keys and deterministic 256-byte payloads. It checks replies, resident sets, hit counts and replay agreement. The fixed, monitored and full clients use 5,000 slots under noeviction. Native allkeys-lru and allkeys-lfu use a byte ceiling calibrated with 5,000 reference values. These are deployment comparisons, not exactly equal slot budgets. The client measures service time without an external origin. Client RSS includes Python and logging arrays. See [Redis eviction](https://redis.io/docs/latest/develop/reference/eviction/), [INFO](https://redis.io/docs/latest/commands/info/) and [ACL](https://redis.io/docs/latest/operate/oss_and_stack/management/security/acl/).

For a hosted run, open **Actions → Redis validation → Run workflow** on main. The workflow starts Redis on Ubuntu, runs the tests and experiments, captures browser screenshots of the execution log and report, then commits the evidence to main in a new directory under `evidence/live/`. Run the audit with that directory as its argument. Keep the run ID alongside any results cited in the paper.
