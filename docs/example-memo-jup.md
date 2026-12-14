# Token memo: Jupiter (JUP)

Generated 2026-12-14 11:52 UTC. Every figure names the endpoint it came from. Missing data is shown as 'not returned', never estimated.

| Figure | Value | Source |
|---|---|---|
| Price (USD) | $0.19918 | CoinGecko /coins/{id} market_data.current_price |
| Market cap (USD) | $661,155,395 | CoinGecko market_data.market_cap |
| 24h volume (USD) | $31,488,687 | CoinGecko market_data.total_volume |
| 24h / 7d / 30d change | -1.80% / -6.25% / -22.90% | CoinGecko market_data.price_change_percentage_* |
| All-time high (USD) | $2.00 (-90.04% from ATH) | CoinGecko market_data.ath |
| Circulating supply | 3,319,369,204.37 | CoinGecko market_data.circulating_supply |
| Total supply | 6,861,485,413.2057 | CoinGecko market_data.total_supply |
| 7d high / low (USD) | $0.21351 / $0.186552 | CoinGecko /coins/{id}/market_chart?days=7 |
| Onchain mint supply | 6,861,485,325.9917 | Solana RPC getTokenSupply |
| Mint authority | none (revoked) | Solana RPC getAccountInfo, SPL mint layout |
| Freeze authority | none (revoked) | Solana RPC getAccountInfo, SPL mint layout |

7d price shape (CoinGecko market_chart): `█▆▅▅▄▄▅▅▅▄▄▄▄▃▃▄▄▇▄▅▆▆▆▆▅▅▄▃▃▂▂▁▂▁▂▂▃▃▄▃▃▃▃▆▅▅▆▆`

## Same-category comparables (Decentralized Exchange (DEX))

| Token | Price | Market cap | 24h volume | 24h % |
|---|---|---|---|---|
| HYPE | $61.72 | $14,660,949,101 | $607,886,605 | +1.64% |
| UNI | $4.00 | $2,423,924,451 | $173,437,116 | +1.41% |
| ASTER | $0.391037 | $989,276,907 | $43,711,618 | -2.19% |
| PUMP | $0.00246685 | $861,491,440 | $38,990,299 | +2.13% |
| CAKE | $1.40 | $526,781,252 | $26,017,844 | -0.88% |

Source: CoinGecko /coins/markets?category=... (top by market cap, this token excluded).

## Derived checks (formula shown)

- Turnover = 24h volume / market cap = 0.0476
- Circulating share = circulating / total supply = 48.4%
- 7d volatility = stdev of log returns between the hourly points CoinGecko returned = 0.0087
- Category median turnover (top peers) = 0.0453; this token trades at 1.05x that median.
- Supply cross-check: CoinGecko total 6,861,485,413.2057 vs onchain 6,861,485,325.9917 (gap 0.00%).

## Flags

- ⚠ Low float: only 48.4% of total supply circulates; future unlocks can dilute holders.

## Data that could not be fetched

- Solana RPC getTokenLargestAccounts not fetched: HTTP Error 429: Too Many Requests

## Sources

- https://api.coingecko.com/api/v3/coins/jupiter-exchange-solana?localization=false&tickers=false&community_data=false&developer_data=false
- https://api.coingecko.com/api/v3/coins/jupiter-exchange-solana/market_chart?vs_currency=usd&days=7
- https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&category=decentralized-exchange&order=market_cap_desc&per_page=8&page=1
- Solana RPC getTokenSupply + getAccountInfo + getTokenLargestAccounts (public mainnet-beta; any call that failed is listed above)

Market data by [CoinGecko](https://www.coingecko.com). Onchain data via public Solana RPC. This memo is research tooling, not financial advice.
