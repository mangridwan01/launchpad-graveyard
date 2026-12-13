"""Launchpad Graveyard — cohort collector.

Samples Solana launchpad token cohorts (~7 and ~30 days old) through the
CoinGecko onchain Pools Megafilter endpoint, follows each sampled token to
its best pool anywhere on Solana, and classifies survival. Writes
data/snapshot.json, which the static dashboard reads.

Two data modes:
  * default (judges): direct CoinGecko API calls with COINGECKO_API_KEY
    from the environment / .env (Analyst plan or above; megafilter is
    Analyst+). The key is read at runtime and never written anywhere.
  * --via-helper <path>: route reads through a local connector helper
    (author's workspace, where the key lives in a secure vault).
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

LAUNCHPADS = [
    ("pump-fun", "Pump.fun"),
    ("raydium-launchlab", "Raydium LaunchLab"),
    ("meteora-dbc", "Meteora DBC"),
    ("bags-fm", "Bags.fm"),
    ("moonit", "Moonit"),
]
# (label, min_age_hours, max_age_hours) — widened windows so smaller
# launchpads still yield a usable cohort; exact ages are recorded per token.
COHORTS = [("~7 days", 96, 240), ("~30 days", 552, 888)]
SAMPLE_PER_CELL = 80
MAX_PAGES = 40
SLICES = 6          # age sub-windows per cohort (stratified sampling)
PAGES_PER_SLICE = 7  # newest pools listed per slice before sampling


def classify(best_volume_usd):
    """Survival class from the token's best-pool 24h volume (USD)."""
    if best_volume_usd is None or best_volume_usd <= 0:
        return "dead"
    if best_volume_usd < 100:
        return "zombie"
    if best_volume_usd < 10_000:
        return "alive"
    return "thriving"


def systematic_sample(rows, k):
    """Evenly spaced sample across creation-time order (rows pre-sorted)."""
    if len(rows) <= k:
        return list(rows)
    step = len(rows) / k
    return [rows[int(i * step)] for i in range(k)]


def aggregate(tokens):
    counts = {"dead": 0, "zombie": 0, "alive": 0, "thriving": 0}
    for t in tokens:
        counts[t["class"]] += 1
    n = len(tokens)
    alive = counts["alive"] + counts["thriving"]
    graduated = sum(1 for t in tokens if t["graduated"] and t["class"] in ("alive", "thriving"))
    fdvs = [t["best_fdv_usd"] for t in tokens if t["best_fdv_usd"]]
    return {
        "n_sampled": n,
        "counts": counts,
        "survival_pct": round(100 * alive / n, 1) if n else None,
        "graduated_among_alive": graduated,
        "median_best_fdv_usd": round(statistics.median(fdvs), 2) if fdvs else None,
    }


class DirectClient:
    def __init__(self):
        key = os.environ.get("COINGECKO_API_KEY", "")
        if not key and os.path.exists(".env"):
            for line in open(".env"):
                if line.startswith("COINGECKO_API_KEY="):
                    key = line.strip().split("=", 1)[1]
        if not key:
            sys.exit("Set COINGECKO_API_KEY (see .env.example) or use --via-helper.")
        self.key = key

    def get(self, path):
        req = urllib.request.Request(
            "https://pro-api.coingecko.com/api/v3" + path,
            headers={"x-cg-pro-api-key": self.key, "accept": "application/json"},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))


class HelperClient:
    """Reads via the author's vault-backed connector helper (no key in files)."""

    def __init__(self, helper_path):
        self.helper = helper_path

    def get(self, path):
        r = subprocess.run(
            ["python3", self.helper, "raw", path, "--host", "pro", "--max-chars", "400000"],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode != 0:
            raise RuntimeError(f"helper failed for {path}: {r.stderr[:200]}")
        return json.loads(r.stdout)


def fetch_cohort(client, dex, lo, hi, sample_k):
    """Stratified by age sub-window: listing only the newest pools of a wide
    window would collapse the sample onto its youngest edge (high-volume
    launchpads create 800+ pools a day), so each slice is listed and
    sampled separately, preserving the cohort's age spread."""
    width = (hi - lo) / SLICES
    per_slice = max(1, round(sample_k / SLICES))
    rows, indexed, capped = [], 0, False
    for s in range(SLICES):
        slo, shi = int(lo + s * width), int(lo + (s + 1) * width)
        slice_rows = []
        for page in range(1, PAGES_PER_SLICE + 1):
            path = (f"/onchain/pools/megafilter?networks=solana&dexes={dex}"
                    f"&pool_created_hour_min={slo}&pool_created_hour_max={shi}"
                    f"&sort=pool_created_at_desc&page={page}")
            data = client.get(path).get("data", [])
            if not data:
                break
            slice_rows.extend(data)
            if page == PAGES_PER_SLICE:
                capped = True
        indexed += len(slice_rows)
        rows.extend(systematic_sample(slice_rows, per_slice))
    return rows, indexed, capped


def follow_token(client, launchpad_dex, pool):
    attrs = pool["attributes"]
    mint = pool["relationships"]["base_token"]["data"]["id"].removeprefix("solana_")
    name = attrs["name"].split(" / ")[0]
    pools = client.get(f"/onchain/networks/solana/tokens/{mint}/pools?page=1").get("data", [])
    best = None
    for p in pools:
        a = p["attributes"]
        vol = float(a["volume_usd"]["h24"] or 0)
        if best is None or vol > best[0]:
            best = (vol, p)
    if best is None:  # token has no indexed pool left at all
        vol, best_dex, fdv, reserve = 0.0, None, None, None
    else:
        vol, p = best
        best_dex = p["relationships"]["dex"]["data"]["id"]
        fdv = float(p["attributes"]["fdv_usd"]) if p["attributes"].get("fdv_usd") else None
        reserve = float(p["attributes"]["reserve_in_usd"] or 0)
    return {
        "name": name,
        "mint": mint,
        "pool_created_at": attrs["pool_created_at"],
        "launchpad_pool_volume_h24_usd": round(float(attrs["volume_usd"]["h24"] or 0), 2),
        "best_pool_dex": best_dex,
        "best_volume_h24_usd": round(vol, 2),
        "best_fdv_usd": round(fdv, 2) if fdv else None,
        "best_reserve_usd": round(reserve, 2) if reserve is not None else None,
        "n_pools": len(pools),
        "graduated": bool(best_dex and best_dex != launchpad_dex),
        "class": classify(vol),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--via-helper", help="path to vault-backed connector helper")
    ap.add_argument("--out", default="data/snapshot.json")
    ap.add_argument("--sample", type=int, default=SAMPLE_PER_CELL)
    args = ap.parse_args()
    client = HelperClient(args.via_helper) if args.via_helper else DirectClient()

    cells = []
    for dex, label in LAUNCHPADS:
        for cohort_label, lo, hi in COHORTS:
            rows, indexed, capped = fetch_cohort(client, dex, lo, hi, args.sample)
            # de-duplicate by base token (a token can have >1 launchpad pool)
            seen, sample = set(), []
            for r in rows:
                mint = r["relationships"]["base_token"]["data"]["id"]
                if mint not in seen:
                    seen.add(mint)
                    sample.append(r)
            print(f"{label} {cohort_label}: indexed>={indexed} capped={capped} sampled={len(sample)}", flush=True)
            with ThreadPoolExecutor(max_workers=6) as ex:
                tokens = list(ex.map(lambda p: follow_token(client, dex, p), sample))
            cells.append({
                "launchpad_dex": dex,
                "launchpad": label,
                "cohort": cohort_label,
                "age_window_hours": [lo, hi],
                "n_indexed_pools": indexed,
                "indexed_capped_at_page_limit": capped,
                **aggregate(tokens),
                "tokens": sorted(tokens, key=lambda t: -t["best_volume_h24_usd"]),
            })

    snapshot = {
        "project": "Launchpad Graveyard — Solana Launch Survival Study",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "CoinGecko API onchain endpoints (Pools Megafilter + token pools), network=solana",
        "methodology": (
            "For each launchpad and age cohort, the creation window was split into "
            "six age slices; pools in each slice were listed through the CoinGecko "
            "megafilter (creation-time order, up to 140 per slice), de-duplicated by "
            "token, and systematically sampled per slice so the sample keeps the "
            "cohort's full age spread instead of collapsing onto its youngest edge. Each sampled token "
            "was followed to its highest-24h-volume pool on any Solana DEX, so a "
            "token that graduated off its launchpad still counts as alive. Classes "
            "by best-pool 24h volume: dead $0, zombie <$100, alive $100-$10k, "
            "thriving >=$10k. Denominator caveat: the cohort is pools still returned "
            "by the megafilter index for that window; launches the index has pruned "
            "entirely are not counted, so survival rates are upper bounds."
        ),
        "cells": cells,
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(snapshot, f, indent=1)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
