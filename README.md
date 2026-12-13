# Launchpad Graveyard — Solana Launch Survival Study

**Track: Analytics, Data & Media** — *Long Tail: a CoinGecko API Hackathon on Solana* (Superteam Earn).

**What are the odds a Solana launchpad token is still trading a week — or a month — after launch?**

This project samples launch cohorts from five Solana launchpads (Pump.fun, Raydium LaunchLab,
Meteora DBC, Bags.fm, Moonit) through the CoinGecko API, follows every sampled token to its
best pool **anywhere on Solana** — so a token that graduated off its launchpad still counts as
alive — and classifies survival by real 24h trading volume:

| Class | Best-pool 24h volume |
|---|---|
| 💀 Dead | $0 |
| 🧟 Zombie | >$0 and <$100 |
| 🌱 Alive | $100 – $10,000 |
| 🔥 Thriving | ≥$10,000 |

The result is a static dashboard (`index.html`) over a timestamped, reproducible data snapshot
(`data/snapshot.json`): survival bars per launchpad and cohort age, the full counts table, and
the named survivors. Headline findings from the shipped snapshot are summarised on the dashboard
itself — every number there is computed from the snapshot, none is hand-typed.

> This is a data study, not financial advice. It does not trade, connect a wallet, or sign anything.

## Quickstart (for judges)

Requires Python 3.11+. **No third-party dependencies** — standard library only.

### 1. View the shipped snapshot — no API key, no network

```bash
python -m http.server 8000
# open http://localhost:8000
```

The dashboard renders `data/snapshot.json`, a real CoinGecko API snapshot with its generation
timestamp and methodology embedded in the file.

### 2. Re-collect fresh data with your own key

```bash
cp .env.example .env        # paste your CoinGecko Analyst (or above) key into .env
python -m src.collect       # rewrites data/snapshot.json (~5 minutes, ~1,000 API calls)
python -m http.server 8000
```

### 3. Tests

```bash
python -m unittest discover -s tests -v
```

Three tests verify the survival-class boundaries, the systematic sampler, and the aggregation math.

## How CoinGecko API is used

All data comes from the CoinGecko API's **onchain endpoints** (base
`https://pro-api.coingecko.com/api/v3` for Pro/Analyst keys):

| Endpoint | Used for |
|---|---|
| `GET /onchain/pools/megafilter?networks=solana&dexes=<launchpad>&pool_created_hour_min=…&pool_created_hour_max=…&sort=pool_created_at_desc` | Listing each launchpad's launch cohort by pool-creation age. The megafilter is an Analyst-plan endpoint — its `pool_created_hour_min/max` age filter is what makes an honest cohort study possible at all. |
| `GET /onchain/networks/solana/tokens/{mint}/pools` | Following each sampled token to all of its Solana pools, so survival is judged on its **best** pool — not just the launchpad pool it was born in. This graduation correction matters: a graduated token's launchpad pool goes quiet precisely because the token succeeded. |

**Sampling design.** Each cohort window (~7 days = 96–240h old, ~30 days = 552–888h old) is split
into six age slices; pools per slice are listed (up to 140) and systematically sampled, so the
sample keeps the cohort's full age spread instead of collapsing onto its youngest edge
(high-volume launchpads create 800+ pools a day — a naive "newest 800" sample of a 4–10-day
window is all 4 days old; we measured this and fixed it). Tokens are de-duplicated by mint.
Up to 80 tokens per launchpad × cohort cell are followed; every cell reports its own `n`.

**Honest caveat (also on the dashboard).** The denominator is pools still returned by the
megafilter index for the creation window. Launches the index has pruned entirely are not counted,
so survival rates are **upper bounds** — the true graveyard is at least this big. Older cohorts
of smaller launchpads are thin in the index (e.g. Moonit has no ~30-day cohort at all), which the
dashboard shows rather than hides.

**Key handling.** The key is read from `COINGECKO_API_KEY` / `.env` at runtime, sent only as the
`x-cg-pro-api-key` header to CoinGecko, and never written to any file. `.env` is git-ignored;
`.env.example` contains a placeholder only. In the author's workspace the shipped snapshot was
collected through a vault-backed connector helper (`--via-helper`), so no key ever touched disk.

**Attribution.** The dashboard credits "Data by CoinGecko API" with a link wherever the data is shown.

## How Solana is used

Everything measured is Solana onchain activity: the five launchpads are Solana DEXes in
CoinGecko's onchain index (`pump-fun`, `raydium-launchlab`, `meteora-dbc`, `bags-fm`, `moonit`),
cohorts are Solana pools filtered by creation time, and each token is followed across **all** its
Solana pools (PumpSwap, Raydium, Meteora DAMM, …) to judge whether it still trades. "Graduated"
is reported explicitly: still trading, with its best pool no longer on the launchpad it was born on.

## Screenshots

![Dashboard headline](docs/screenshot-dashboard.png)
*Headline cards and survival bars, computed from the shipped snapshot.*

![Survival table](docs/screenshot-table.png)
*Full counts per launchpad and cohort, with sample sizes and median ages.*

![Survivors](docs/screenshot-survivors.png)
*The named ~30-day survivors and where on Solana they trade now.*

## Project layout

```
index.html          static dashboard (no CDN, hand-rolled bars/tables)
data/snapshot.json  timestamped CoinGecko snapshot the dashboard renders
src/collect.py      cohort sampler + token follow-up + classification
tests/              classification / sampling / aggregation tests
docs/               screenshots
```
