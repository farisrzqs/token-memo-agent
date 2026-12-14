# Token Memo Agent

A due-diligence agent for Solana tokens. Give it a CoinGecko coin id (or a
Solana mint address) and it writes a one-page memo in which **every figure
names the endpoint it came from**, every derived figure shows its formula,
and a field the API does not return is printed as `not returned` — never
estimated, never invented.

Built for the Superteam Earn **Long Tail: AI Agents with CoinGecko Data**
track. This is a new project, built during the hackathon (December 2026);
there is no pre-existing codebase behind it.

![Live memo for Jupiter (JUP), generated 2026-12-14](docs/screenshots/memo-jupiter-live.png)

## The problem

Token research is full of numbers with no provenance: a market cap copied
from a screenshot, a supply figure nobody checked against the mint, a
"low float" claim with no arithmetic behind it. An agent that summarises
tokens is only useful if a reader can trace each number back to data and
see exactly which checks were run — and which data could not be fetched.

Token Memo Agent does that one job end to end: gather CoinGecko market
data, gather Solana onchain data, cross-check the two against each other,
apply stated rule thresholds, and print a memo a human can audit line by
line. It does not trade, hold keys, or give price targets.

## Quick start (offline, 30 seconds)

Python 3.10+, standard library only — nothing to install.

```bash
git clone <this-repo>
cd token-memo-agent
python3 token_memo.py --sample
```

`--sample` runs on a bundled fixture with illustrative figures, clearly
labelled as a sample. No network, no API key. It shows the full memo
shape: figure table with sources, same-category comparables, derived
checks with formulas, flags, and the sources list.

## Live usage

```bash
# By CoinGecko coin id (the Solana mint is auto-detected from the
# coin's platforms.solana entry when CoinGecko returns one)
python3 token_memo.py --coin jupiter-exchange-solana
python3 token_memo.py --coin bonk

# By Solana mint only (onchain section, no market data)
python3 token_memo.py --mint JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN

# Write the memo as markdown, a standalone HTML report, and/or JSON
# for other agents and tools
python3 token_memo.py --coin bonk --out memo.md --html memo.html --json memo.json
```

A real generated example is committed at
[`docs/example-memo-jup.md`](docs/example-memo-jup.md) (and
[`docs/example-memo-jup.html`](docs/example-memo-jup.html)), produced by
the first command above on 2026-12-14.

## Setup

No dependencies. Configuration is optional — the agent runs on the
CoinGecko free tier and the public Solana RPC with no key at all:

```bash
cp .env.example .env   # then fill in your own values; never commit .env
```

| Variable | Meaning |
|---|---|
| `COINGECKO_API_KEY` | Optional CoinGecko API key. Raises rate limits and unlocks plan endpoints. |
| `COINGECKO_API_PLAN` | `demo` (default, `api.coingecko.com` + `x-cg-demo-api-key`) or `pro` for Analyst/Lite keys (`pro-api.coingecko.com` + `x-cg-pro-api-key`). |
| `SOLANA_RPC_URL` | Optional RPC override. Default `https://api.mainnet-beta.solana.com`. A dedicated RPC avoids the public endpoint's rate limit (see Limitations). |

A local `.env` file is loaded automatically; variables already exported in
the shell take precedence. `.env` is git-ignored and `.env.example`
contains no real keys.

## How CoinGecko API is used

CoinGecko data drives the whole memo. Four REST endpoints are called
(plain REST, no SDK — the agent stays dependency-free):

| Endpoint | What the memo takes from it |
|---|---|
| `GET /coins/{id}` | Name, symbol, categories, `platforms.solana` mint (auto-detection), and `market_data`: price, market cap, 24h volume, 24h/7d/30d change, all-time high, circulating/total supply. |
| `GET /coins/{id}/market_chart?vs_currency=usd&days=7` | 7d high/low, a price-shape sparkline, and 7d volatility (stdev of log returns between the points CoinGecko returned). |
| `GET /coins/categories/list` | Maps the coin's category display name to its category id (display names are not slugs). |
| `GET /coins/markets?vs_currency=usd&category=...` | Top same-category comparables by market cap (this token excluded) and the category median turnover the token is benchmarked against. |

Every figure in the memo table carries its endpoint and field name in a
Source column, the full request URLs are listed under Sources, and market
data is attributed to [CoinGecko](https://www.coingecko.com) in the memo,
the HTML report, and the JSON output. If a call fails, the memo says so
under "Data that could not be fetched" instead of filling the gap.

## How Solana is used

The Solana side reads live onchain state for the token's mint — the mint
is auto-detected from CoinGecko's `platforms.solana`, or given directly
with `--mint` for tokens CoinGecko does not list. Three JSON-RPC calls
against Solana mainnet-beta:

| RPC method | What the memo takes from it |
|---|---|
| `getTokenSupply` | Onchain mint supply and decimals. |
| `getAccountInfo` (base64) | The raw SPL mint account, parsed locally (82-byte layout): **mint authority** and **freeze authority** — live or revoked. "Revoked" is only printed when the account was actually returned and parsed; otherwise the memo says `not returned`. |
| `getTokenLargestAccounts` | Largest token accounts, for top-1/5/10 holder concentration as a share of onchain supply. |

The two data sources are then **cross-checked against each other**:
CoinGecko's reported total supply vs the onchain mint supply, with the
gap printed. A gap over 5% is flagged ("trust neither until explained").

Each RPC call degrades independently. The public RPC rate-limits the
expensive `getTokenLargestAccounts` call (HTTP 429) far more often than
the cheap ones; when that happens the memo still shows supply and
authorities, lists the failed call by name, and simply omits the
concentration figure rather than guessing it. The committed Jupiter
example shows exactly this behaviour.

## Derived checks and flags

All thresholds are constants at the top of `token_memo.py` and are stated
in the memo, so a reader can disagree with them:

- **Turnover** = 24h volume / market cap. Flagged thin below `0.01`.
- **Circulating share** = circulating / total supply. Flagged as low
  float below `50%`.
- **7d volatility** = stdev of log returns from `market_chart` points.
- **Category benchmark** = this token's turnover vs the median turnover
  of its top same-category peers.
- **Holder concentration** = sum of largest token accounts / onchain
  supply (top 1, 5, 10). Flagged when the top 10 hold over `50%`.
  Token accounts are not owners — exchange wallets are included, and the
  memo says so.
- **Supply cross-check** = CoinGecko total vs onchain supply (above).
- **Live mint / freeze authority** are flagged with the authority address.

No flag triggered is reported as exactly that — "these specific checks
passed" — never as a safety verdict.

## Screenshots

Live Jupiter memo (CoinGecko + Solana RPC, generated 2026-12-14):

![Live Jupiter memo](docs/screenshots/memo-jupiter-live.png)

Offline `--sample` memo (bundled fixture, illustrative figures, shows the
holder-concentration and freeze-authority flags):

![Offline sample memo](docs/screenshots/memo-sample-offline.png)

Demo video (≤3 minutes): `https://youtu.be/J-izDB7WBlU`

## Tests

```bash
python3 -m unittest test_token_memo -v
```

12 offline tests cover SPL mint parsing (revoked vs live authorities,
base58 decoding), the analysis flags on the sample fixture, missing-data
labelling, sub-dollar price precision, partial RPC failure (a 429 on
`getTokenLargestAccounts` must keep supply/authority data and must not
claim an authority is revoked on no data), `.env` loading, pro-plan
host/header selection, and HTML rendering. No test touches the network.

## Limitations

- The public Solana RPC rate-limits `getTokenLargestAccounts`; holder
  concentration may be missing on a given run (the memo says so). Set
  `SOLANA_RPC_URL` to a dedicated RPC for reliable concentration data.
- Same-category comparables are CoinGecko's category peers across all
  chains, not Solana-only — a DEX token is benchmarked against DEX tokens
  everywhere. That is deliberate for turnover comparison, but worth
  knowing.
- Holder concentration counts token accounts, not beneficial owners.
- Category comparables use the coin's first listed category only.
- This is research tooling, not financial advice. It gathers traceable
  figures and lists what to check next; it does not recommend buying or
  selling anything.

## Attribution and license

Market data by [CoinGecko](https://www.coingecko.com). Onchain data via
public Solana RPC. MIT license — see [`LICENSE`](LICENSE).
