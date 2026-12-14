#!/usr/bin/env python3
"""Token Memo Agent — grounded due diligence for Solana tokens.

Give it a CoinGecko coin id (or a Solana mint). It gathers market data from
the CoinGecko API and onchain supply / authority / holder data from a public
Solana RPC endpoint, then writes a short memo where every figure names the
endpoint it came from. A field the API does not return is printed as
"not returned", never estimated. Derived figures show their formula.

Usage:
    python3 token_memo.py --coin jupiter-exchange-solana
    python3 token_memo.py --coin bonk --html memo.html
    python3 token_memo.py --mint JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN
    python3 token_memo.py --sample          # offline fixture, no network

Environment (or a local .env file, see .env.example; never commit real keys):
    COINGECKO_API_KEY   optional CoinGecko API key
    COINGECKO_API_PLAN  "demo" (default) or "pro" for Analyst/Lite keys
    SOLANA_RPC_URL      optional RPC override (default: public mainnet-beta)

Python 3.10+, standard library only. No trading, no keys, no price targets.
"""
import argparse
import base64
import html
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

CG_BASE = "https://api.coingecko.com/api/v3"
DEFAULT_RPC = "https://api.mainnet-beta.solana.com"

# Rule thresholds. Stated in the memo so a reader can disagree with them.
THIN_TURNOVER = 0.01        # 24h volume / market cap below this = thin
CONCENTRATED_TOP10 = 0.50   # top-10 token accounts holding over half supply
LOW_FLOAT = 0.50            # circulating share of total supply below this

SAMPLE = {
    "coin": {
        "id": "sample-token", "name": "Sample Token", "symbol": "smpl",
        "categories": ["Sample Category"],
        "platforms": {"solana": "SampleMint1111111111111111111111111111111"},
        "market_data": {
            "current_price": {"usd": 2.0}, "market_cap": {"usd": 200_000_000},
            "total_volume": {"usd": 4_000_000},
            "price_change_percentage_24h": -1.5,
            "price_change_percentage_7d": 6.0,
            "price_change_percentage_30d": -20.0,
            "ath": {"usd": 5.0}, "ath_change_percentage": {"usd": -60.0},
            "circulating_supply": 100_000_000, "total_supply": 250_000_000,
            "max_supply": 250_000_000,
        },
    },
    "chart_prices": [[0, 1.9], [1, 1.95], [2, 2.1], [3, 2.0]],
    "comparables": [
        {"id": "peer-a", "symbol": "pa", "current_price": 1.0,
         "market_cap": 300_000_000, "total_volume": 9_000_000,
         "price_change_percentage_24h": 2.0},
        {"id": "peer-b", "symbol": "pb", "current_price": 0.5,
         "market_cap": 100_000_000, "total_volume": 500_000,
         "price_change_percentage_24h": -3.0},
    ],
    "onchain": {
        "mint": "SampleMint1111111111111111111111111111111",
        "supply_ui": "250000000", "decimals": 6,
        "mint_authority": None, "freeze_authority": "SampleFreeze111",
        "authorities_known": True, "errors": [],
        "largest": [{"address": "AcctA", "uiAmount": 75_000_000},
                    {"address": "AcctB", "uiAmount": 50_000_000}],
    },
}


def fetch_json(url, headers=None, payload=None):
    req = urllib.request.Request(url, headers=headers or {})
    if payload is not None:
        req.data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def load_dotenv(path=".env"):
    """Minimal .env loader (stdlib only). Existing environment wins, so a
    key exported in the shell is never overridden by the file."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip().strip("'\"")
        if name and value and name not in os.environ:
            os.environ[name] = value


def cg_get(path):
    headers = {"Accept": "application/json"}
    key = os.environ.get("COINGECKO_API_KEY")
    base = CG_BASE
    if key:
        if os.environ.get("COINGECKO_API_PLAN", "demo").lower() == "pro":
            base = "https://pro-api.coingecko.com/api/v3"
            headers["x-cg-pro-api-key"] = key
        else:
            headers["x-cg-demo-api-key"] = key
    url = base + path
    return fetch_json(url, headers), url


def rpc(method, params):
    url = os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC)
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    body = None
    for attempt in range(3):
        try:
            body = fetch_json(url, payload=payload)
            break
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))  # public RPC rate limit: back off
    if "error" in body:
        raise RuntimeError(f"Solana RPC {method}: {body['error']}")
    return body.get("result")


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    pad = len(raw) - len(raw.lstrip(b"\x00"))
    return "1" * pad + (out or "")


def parse_mint_account(data_b64):
    """Parse an SPL mint account (82 bytes): authorities, supply, decimals."""
    raw = base64.b64decode(data_b64)
    if len(raw) < 82:
        raise ValueError(f"mint account too short: {len(raw)} bytes")

    def authority(offset):
        if int.from_bytes(raw[offset:offset + 4], "little") == 0:
            return None
        return b58encode(raw[offset + 4:offset + 36])

    return {
        "mint_authority": authority(0),
        "supply_raw": int.from_bytes(raw[36:44], "little"),
        "decimals": raw[44],
        "freeze_authority": authority(46),
    }


def onchain_snapshot(mint):
    """Each RPC call degrades on its own: the public RPC rate-limits the
    expensive getTokenLargestAccounts call (HTTP 429) far more often than
    the cheap ones, and that must not throw away supply/authority data
    that already arrived. Failures land in snapshot["errors"].
    authorities_known separates "revoked" (parsed, empty) from "unknown"
    (account not returned) — the memo must never claim revoked on no data."""
    snap = {"mint": mint, "supply_ui": None, "decimals": None,
            "mint_authority": None, "freeze_authority": None,
            "authorities_known": False, "largest": [], "errors": []}
    calls = [
        ("getTokenSupply", [mint]),
        ("getAccountInfo", [mint, {"encoding": "base64"}]),
        ("getTokenLargestAccounts", [mint]),
    ]
    for i, (method, params) in enumerate(calls):
        if i:
            time.sleep(1.5)  # stay under the public RPC burst limit
        try:
            value = rpc(method, params)["value"]
        except Exception as exc:
            snap["errors"].append(f"Solana RPC {method} not fetched: {exc}")
            continue
        if method == "getTokenSupply" and value:
            snap["supply_ui"] = value.get("uiAmountString")
            snap["decimals"] = value.get("decimals")
        elif method == "getAccountInfo" and value:
            try:
                parsed = parse_mint_account(value["data"][0])
            except Exception as exc:
                snap["errors"].append(f"mint account not parsed: {exc}")
            else:
                snap["mint_authority"] = parsed["mint_authority"]
                snap["freeze_authority"] = parsed["freeze_authority"]
                snap["authorities_known"] = True
        elif method == "getTokenLargestAccounts" and value:
            snap["largest"] = [{"address": a["address"],
                                "uiAmount": a.get("uiAmount")} for a in value]
    return snap


def category_slug(name):
    """CoinGecko category display names are not slugs; map via the
    official /coins/categories/list (falls back to a naive slug)."""
    try:
        listing, _ = cg_get("/coins/categories/list")
        for entry in listing:
            if entry.get("name", "").lower() == name.lower():
                return entry["category_id"]
    except Exception as exc:
        print(f"warning: category list not fetched ({exc}); "
              "using a naive slug", file=sys.stderr)
    return name.lower().replace(" ", "-")


def gather(coin_id=None, mint=None):
    """Collect CoinGecko + Solana data. Each source is optional-but-labelled:
    a failed call is recorded in `errors`, never silently replaced."""
    data = {"errors": [], "sources": []}
    coin = None
    if coin_id:
        coin, url = cg_get(f"/coins/{coin_id}?localization=false&tickers=false"
                           "&community_data=false&developer_data=false")
        data["sources"].append(url)
        try:
            chart, url = cg_get(f"/coins/{coin_id}/market_chart"
                                "?vs_currency=usd&days=7")
            data["chart_prices"] = chart.get("prices", [])
            data["sources"].append(url)
        except Exception as exc:
            data["errors"].append(f"market_chart not fetched: {exc}")
        categories = [c for c in coin.get("categories", []) if c]
        if categories:
            slug = category_slug(categories[0])
            try:
                peers, url = cg_get("/coins/markets?vs_currency=usd"
                                    f"&category={slug}&order=market_cap_desc"
                                    "&per_page=8&page=1")
                data["comparables"] = [p for p in peers
                                       if p.get("id") != coin_id][:5]
                data["category"] = categories[0]
                data["sources"].append(url)
            except Exception as exc:
                data["errors"].append(f"category comparables not fetched: {exc}")
        if not mint:
            mint = (coin.get("platforms") or {}).get("solana") or None
    data["coin"] = coin
    if mint:
        snap = onchain_snapshot(mint)
        data["onchain"] = snap
        data["errors"].extend(snap.pop("errors", []))
        if snap.get("supply_ui") or snap.get("authorities_known") \
                or snap.get("largest"):
            data["sources"].append(
                "Solana RPC getTokenSupply + getAccountInfo + "
                "getTokenLargestAccounts (public mainnet-beta; "
                "any call that failed is listed above)")
    return data


def fmt(value, money=False):
    if value is None:
        return "not returned"
    if money:
        if abs(value) >= 1000:
            return f"${value:,.0f}"
        if abs(value) >= 1:
            return f"${value:,.2f}"
        return f"${value:.6g}"  # sub-dollar tokens keep real precision
    if isinstance(value, float):
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return f"{value:,}"


def pct(value):
    return "not returned" if value is None else f"{value:+.2f}%"


def analyse(data):
    """Derived figures + flags. Every derived figure carries its formula."""
    coin = data.get("coin") or {}
    md = coin.get("market_data", {})
    mcap = (md.get("market_cap") or {}).get("usd")
    volume = (md.get("total_volume") or {}).get("usd")
    circ, total = md.get("circulating_supply"), md.get("total_supply")
    out = {"flags": [], "derived": []}

    if volume and mcap:
        ratio = volume / mcap
        out["turnover"] = ratio
        out["derived"].append(
            f"Turnover = 24h volume / market cap = {ratio:.4f}")
        if ratio < THIN_TURNOVER:
            out["flags"].append(
                f"Thin turnover ({ratio:.4f} < {THIN_TURNOVER}): exits may "
                "move the price more than the chart suggests.")
    if circ and total:
        share = circ / total
        out["float_share"] = share
        out["derived"].append(
            f"Circulating share = circulating / total supply = {share:.1%}")
        if share < LOW_FLOAT:
            out["flags"].append(
                f"Low float: only {share:.1%} of total supply circulates; "
                "future unlocks can dilute holders.")
    prices = [p[1] for p in data.get("chart_prices", []) if p and p[1]]
    if len(prices) >= 3:
        out["week_high"], out["week_low"] = max(prices), min(prices)
        returns = [math.log(b / a) for a, b in zip(prices, prices[1:]) if a]
        if len(returns) >= 2:
            out["volatility"] = statistics.pstdev(returns)
            out["derived"].append(
                "7d volatility = stdev of log returns between the hourly "
                f"points CoinGecko returned = {out['volatility']:.4f}")
    peers = data.get("comparables") or []
    peer_turnover = [p["total_volume"] / p["market_cap"] for p in peers
                     if p.get("total_volume") and p.get("market_cap")]
    if peer_turnover and out.get("turnover") is not None \
            and statistics.median(peer_turnover) > 0:
        median = statistics.median(peer_turnover)
        out["peer_median_turnover"] = median
        out["derived"].append(
            f"Category median turnover (top peers) = {median:.4f}; this "
            f"token trades at {out['turnover'] / median:.2f}x that median.")
    oc = data.get("onchain") or {}
    if oc:
        if oc.get("mint_authority"):
            out["flags"].append(
                "Mint authority is still live "
                f"({oc['mint_authority']}): supply can be increased.")
        if oc.get("freeze_authority"):
            out["flags"].append(
                "Freeze authority is still live "
                f"({oc['freeze_authority']}): token accounts can be frozen.")
        supply_ui = float(oc["supply_ui"]) if oc.get("supply_ui") else None
        amounts = [a["uiAmount"] for a in oc.get("largest", [])
                   if a.get("uiAmount")]
        if supply_ui and amounts:
            for n in (1, 5, 10):
                out[f"top{n}_share"] = sum(amounts[:n]) / supply_ui
            out["derived"].append(
                "Holder concentration = sum of largest token accounts / "
                f"onchain supply: top1 {out['top1_share']:.1%}, "
                f"top5 {out['top5_share']:.1%}, top10 {out['top10_share']:.1%} "
                "(token accounts, not owners; exchange wallets included).")
            if out["top10_share"] > CONCENTRATED_TOP10:
                out["flags"].append(
                    f"Concentrated: top-10 token accounts hold "
                    f"{out['top10_share']:.1%} of onchain supply.")
        if total and supply_ui and total > 0:
            gap = abs(supply_ui - total) / total
            out["supply_gap"] = gap
            out["derived"].append(
                f"Supply cross-check: CoinGecko total {fmt(total)} vs "
                f"onchain {fmt(supply_ui)} (gap {gap:.2%}).")
            if gap > 0.05:
                out["flags"].append(
                    f"Supply mismatch: CoinGecko and onchain totals differ "
                    f"by {gap:.1%}; trust neither until explained.")
    return out


def sparkline(prices, width=48):
    if len(prices) < 2:
        return ""
    step = max(1, len(prices) // width)
    pts = prices[::step][:width]
    lo, hi = min(pts), max(pts)
    blocks = "▁▂▃▄▅▆▇█"
    if hi == lo:
        return blocks[0] * len(pts)
    return "".join(blocks[min(7, int((p - lo) / (hi - lo) * 8))] for p in pts)


def build_memo(data):
    coin = data.get("coin") or {}
    md = coin.get("market_data", {})
    a = analyse(data)
    name = coin.get("name") or (data.get("onchain") or {}).get("mint", "token")
    symbol = str(coin.get("symbol", "")).upper()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows = [] if not coin else [
        ("Price (USD)", fmt((md.get("current_price") or {}).get("usd"), True),
         "CoinGecko /coins/{id} market_data.current_price"),
        ("Market cap (USD)", fmt((md.get("market_cap") or {}).get("usd"), True),
         "CoinGecko market_data.market_cap"),
        ("24h volume (USD)", fmt((md.get("total_volume") or {}).get("usd"), True),
         "CoinGecko market_data.total_volume"),
        ("24h / 7d / 30d change",
         f"{pct(md.get('price_change_percentage_24h'))} / "
         f"{pct(md.get('price_change_percentage_7d'))} / "
         f"{pct(md.get('price_change_percentage_30d'))}",
         "CoinGecko market_data.price_change_percentage_*"),
        ("All-time high (USD)", fmt((md.get("ath") or {}).get("usd"), True) +
         f" ({pct((md.get('ath_change_percentage') or {}).get('usd'))} from ATH)",
         "CoinGecko market_data.ath"),
        ("Circulating supply", fmt(md.get("circulating_supply")),
         "CoinGecko market_data.circulating_supply"),
        ("Total supply", fmt(md.get("total_supply")),
         "CoinGecko market_data.total_supply"),
    ]
    if a.get("week_high") is not None:
        rows.append(("7d high / low (USD)",
                     f"{fmt(a['week_high'], True)} / {fmt(a['week_low'], True)}",
                     "CoinGecko /coins/{id}/market_chart?days=7"))
    oc = data.get("onchain") or {}
    if oc:
        def authority(key):
            if not oc.get("authorities_known"):
                return "not returned"
            return oc.get(key) or "none (revoked)"
        try:
            supply_text = fmt(float(oc["supply_ui"]))
        except (TypeError, ValueError, KeyError):
            supply_text = oc.get("supply_ui") or "not returned"
        rows += [
            ("Onchain mint supply", supply_text,
             "Solana RPC getTokenSupply"),
            ("Mint authority", authority("mint_authority"),
             "Solana RPC getAccountInfo, SPL mint layout"),
            ("Freeze authority", authority("freeze_authority"),
             "Solana RPC getAccountInfo, SPL mint layout"),
        ]
    lines = [f"# Token memo: {name} ({symbol})" if symbol else
             f"# Token memo: {name}", "",
             f"Generated {stamp}. Every figure names the endpoint it came "
             "from. Missing data is shown as 'not returned', never estimated.",
             "", "| Figure | Value | Source |", "|---|---|---|"]
    lines += [f"| {k} | {v} | {s} |" for k, v, s in rows]
    prices = [p[1] for p in data.get("chart_prices", []) if p and p[1]]
    if prices:
        lines += ["", f"7d price shape (CoinGecko market_chart): "
                      f"`{sparkline(prices)}`"]
    peers = data.get("comparables") or []
    if peers:
        lines += ["", f"## Same-category comparables ({data.get('category')})",
                  "", "| Token | Price | Market cap | 24h volume | 24h % |",
                  "|---|---|---|---|---|"]
        for p in peers:
            lines.append(
                f"| {str(p.get('symbol', '')).upper()} | "
                f"{fmt(p.get('current_price'), True)} | "
                f"{fmt(p.get('market_cap'), True)} | "
                f"{fmt(p.get('total_volume'), True)} | "
                f"{pct(p.get('price_change_percentage_24h'))} |")
        lines.append("")
        lines.append("Source: CoinGecko /coins/markets?category=... "
                     "(top by market cap, this token excluded).")
    lines += ["", "## Derived checks (formula shown)", ""]
    lines += [f"- {d}" for d in a["derived"]] or ["- None computable."]
    lines += ["", "## Flags", ""]
    lines += [f"- ⚠ {f}" for f in a["flags"]] or [
        "- No flag triggered under the stated thresholds. That is not a "
        "safety verdict; it only means these specific checks passed."]
    if data.get("errors"):
        lines += ["", "## Data that could not be fetched", ""]
        lines += [f"- {e}" for e in data["errors"]]
    lines += ["", "## Sources", ""]
    lines += [f"- {s}" for s in data.get("sources", [])]
    lines += ["", "Market data by [CoinGecko](https://www.coingecko.com). "
              "Onchain data via public Solana RPC. This memo is research "
              "tooling, not financial advice.", ""]
    return "\n".join(lines)


def _md_inline(text):
    """Escape, then re-allow the two inline marks our own memo emits."""
    out = html.escape(text)
    out = re.sub(r"\[([^\]]+)\]\((https://[^)\s]+)\)",
                 r'<a href="\2">\1</a>', out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return out


def _md_to_html(memo):
    """Render the exact markdown build_memo produced (headings, tables,
    lists, paragraphs) so the HTML report can never drift from the memo."""
    lines, out, i = memo.splitlines(), [], 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("|") and i + 1 < len(lines) \
                and set(lines[i + 1]) <= set("|- "):
            head = [c.strip() for c in line.strip("|").split("|")]
            out.append("<table><thead><tr>" + "".join(
                f"<th>{_md_inline(c)}</th>" for c in head) + "</tr></thead>"
                "<tbody>")
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip("|").split("|")]
                out.append("<tr>" + "".join(
                    f"<td>{_md_inline(c)}</td>" for c in cells) + "</tr>")
                i += 1
            out.append("</tbody></table>")
        elif line.startswith("## "):
            out.append(f"<h2>{_md_inline(line[3:])}</h2>"); i += 1
        elif line.startswith("# "):
            out.append(f"<h1>{_md_inline(line[2:])}</h1>"); i += 1
        elif line.startswith("- "):
            out.append("<ul>")
            while i < len(lines) and lines[i].startswith("- "):
                out.append(f"<li>{_md_inline(lines[i][2:])}</li>"); i += 1
            out.append("</ul>")
        elif line.strip():
            out.append(f"<p>{_md_inline(line)}</p>"); i += 1
        else:
            i += 1
    return "\n".join(out)


def build_html(data):
    memo = build_memo(data)
    coin = data.get("coin") or {}
    title = html.escape(f"Token memo: {coin.get('name', 'Solana token')}")
    body = _md_to_html(memo)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{font-family:Georgia,serif;background:#f7f4ec;color:#1d1a14;margin:0;
padding:48px 20px}}
main{{max-width:860px;margin:0 auto;background:#fffdf7;border:1px solid #ddd3bd;
border-radius:10px;padding:40px 44px;box-shadow:0 2px 14px rgba(60,50,20,.08)}}
h1{{font-size:30px;margin:0 0 8px}} h2{{font-size:20px;margin:30px 0 10px;
border-bottom:1px solid #e5dcc4;padding-bottom:6px}}
p,li{{line-height:1.55}} code{{font-family:ui-monospace,Menlo,monospace;
background:#f1ead8;padding:2px 6px;border-radius:4px}}
table{{border-collapse:collapse;width:100%;margin:14px 0;font-size:14px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #e5dcc4;
vertical-align:top}} th{{background:#f7f1de}}
td:nth-child(2){{font-family:ui-monospace,Menlo,monospace;white-space:nowrap}}
a{{color:#1a6b4a}}
footer{{max-width:860px;margin:14px auto 0;color:#6b6250;font-size:13px}}
</style></head><body><main>{body}</main>
<footer>Market data by <a href="https://www.coingecko.com">CoinGecko</a> ·
Onchain data via public Solana RPC · Generated by Token Memo Agent</footer>
</body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coin", help="CoinGecko coin id, e.g. bonk")
    parser.add_argument("--mint", help="Solana mint (auto-detected from "
                                       "CoinGecko platforms when omitted)")
    parser.add_argument("--sample", action="store_true",
                        help="Offline fixture demo, no network")
    parser.add_argument("--out", help="Write memo markdown to this file")
    parser.add_argument("--html", help="Also write a standalone HTML report")
    parser.add_argument("--json", help="Also write raw data + analysis JSON "
                                       "(for other agents/tools)")
    args = parser.parse_args()
    load_dotenv()
    if args.coin and not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.coin):
        parser.error("--coin is a CoinGecko coin id slug, e.g. bonk or "
                     "jupiter-exchange-solana (lowercase, hyphens)")
    if args.mint and not re.fullmatch(
            r"[1-9A-HJ-NP-Za-km-z]{32,44}", args.mint):
        parser.error("--mint must be a base58 Solana address (32-44 chars)")

    if args.sample:
        data = dict(SAMPLE)
        data["sources"] = ["bundled offline fixture (illustrative figures, "
                           "labelled as sample)"]
        data["errors"] = []
        data["category"] = "Sample Category"
    else:
        if not args.coin and not args.mint:
            parser.error("give --coin and/or --mint (or --sample)")
        try:
            data = gather(args.coin, args.mint)
        except (urllib.error.URLError, RuntimeError) as exc:
            print(f"Live fetch failed ({exc}). Check the coin id, or re-run "
                  "with --sample for the offline demo.", file=sys.stderr)
            return 1
    memo = build_memo(data)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(memo)
        print(f"Wrote {args.out}")
    else:
        print(memo)
    if args.html:
        with open(args.html, "w", encoding="utf-8") as fh:
            fh.write(build_html(data))
        print(f"Wrote {args.html}")
    if args.json:
        payload = {"data": data, "analysis": analyse(data),
                   "attribution": "Market data by CoinGecko "
                                  "(https://www.coingecko.com); onchain "
                                  "data via public Solana RPC"}
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, default=str)
        print(f"Wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
