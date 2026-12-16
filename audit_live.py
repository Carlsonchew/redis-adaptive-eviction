"""Audit one archived live run without starting Redis or altering evidence."""
import csv
import json
import math
import sys
from pathlib import Path
from statistics import mean

KINDS = ("stable", "abrupt", "scan")
MODES = ("fixed", "monitor", "full", "allkeys-lru", "allkeys-lfu")


def load_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def check(ok, context):
    if not ok:
        raise ValueError(context)


def audit(folder):
    rows = load_csv(folder / "live.csv")
    summary = load_csv(folder / "summary.csv")
    check(len(rows) == 150 and len(summary) == 15, "Incomplete result set")
    ordered = {(r["kind"], r["mode"], int(r["seed"])): r for r in rows}
    check(len(ordered) == len(rows), "Duplicate seed, trace and mode")
    meta = json.loads((folder / "environment.json").read_text())
    for kind in KINDS:
        for seed in range(101, 111):
            trace = json.loads(Path(f"results/raw/{kind}-{seed}.json").read_text())
            for mode in MODES:
                tag = f"{seed}-{kind}-{mode}"
                r = ordered[kind, mode, seed]
                item = json.loads((folder / (tag + ".json")).read_text())
                for k, v in r.items():
                    check(str(item[k]) == v, f"{tag}: inconsistent {k}")
                check(item["trace"] == trace["trace"], f"{tag}: wrong input")
                check(item["measured"] == 100000, tag)
                blocks = item["hit_blocks"]
                check(len(blocks) == 100 and all(0 <= h <= 1000 for h in blocks), tag)
                check(sum(blocks) == item["hits"], tag)
                check(10000 - sum(blocks[40:50]) == item["post_miss"], tag)
                check(0 < item["p50_us"] <= item["p95_us"] <= item["p99_us"], tag)
                check(math.isclose(item["requests_s"] * item["seconds"], 100000), tag)
                for field, value in (("keyspace_hits", item["hits"]),
                                     ("keyspace_misses", 100000 - item["hits"]),
                                     ("evicted_keys", item["evictions"])):
                    observed = int(item["after"][field]) - int(item["before"][field])
                    check(observed == value, f"{tag}: {field} mismatch")
                if mode.startswith("allkeys-"):
                    check(item["config"]["maxmemory-policy"] == mode, tag)
                    check(int(item["config"]["maxmemory"]) == meta["limit"], tag)
                    check(item["evictions"] > 0, tag)
                else:
                    check(item["config"]["maxmemory-policy"] == "noeviction", tag)
                    check(item["evictions"] == 0 and item["resident"] <= 5000, tag)
                    matching = [z for z in trace["runs"] if
                                (z["policy"], z["capacity"], z["window"], z["sample"], z["threshold"])
                                == (mode, 5000, 1000, 16, 0.60)]
                    check(len(matching) == 1 and matching[0]["hits"] == blocks, tag)
    for kind in KINDS:
        for mode in MODES:
            selected = [r for r in summary if r["kind"] == kind and r["policy"] == mode]
            check(len(selected) == 1, f"{kind}/{mode}: summary row")
            paired = [ordered[kind, mode, s] for s in range(101, 111)]
            for key, val in selected[0].items():
                if key in ("kind", "policy"):
                    continue
                column = {"hit_pct": "hits", "early_misses": "post_miss"}.get(key, key)
                expected = mean(float(r[column]) for r in paired)
                if key == "hit_pct":
                    expected /= 1000
                check(math.isclose(float(val), expected, rel_tol=1e-10), f"{kind}/{mode}: {key}")
    for name in ("report.png", "execution.png"):
        check((folder / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), name)
    print("PASS: 150 live records, 15 aggregate rows, 9,000 client-managed blocks and two PNG files.")


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
