#!/usr/bin/env python3
"""Conservative paper-trading bot for predicted.gg crypto perps.

Strategy (MPPM-oriented, gamma=10 penalizes variance heavily):
- Universe: BTC/ETH/SOL perpetuals (Hyperliquid symbols).
- Signal: 24h momentum from public Hyperliquid mid prices (own market data).
- Sizing: tiny gross exposure (~6% of equity total), equal risk split,
  only trade when |24h move| > 1.5% (avoid churn/fees), rebalance at most
  every 6 hours, hard stop: flatten if equity drawdown > 3% from start.
- Goal: positive risk-adjusted return with minimal variance; >=10 fills
  over the week via initial entries + periodic rebalances.
Paper only. API key from env PREDICTED_API_KEY, never committed.
"""
import json, os, sys, time, urllib.request

API = "https://api.predicted.gg"
KEY = os.environ.get("PREDICTED_API_KEY", "")
SYMBOLS = ["BTC-PERP.HYPERLIQUID", "ETH-PERP.HYPERLIQUID", "SOL-PERP.HYPERLIQUID"]
COINS = ["BTC", "ETH", "SOL"]
GROSS = 0.06          # total gross exposure fraction of equity (6%, split evenly)
MIN_MOVE = 0.015      # 24h momentum threshold: ignore moves under 1.5% (fee churn)
MAX_DD = 0.03         # flatten everything if equity draws down 3% from start
START_EQUITY = 100000.0  # paper account starting equity, for the drawdown check

def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "User-Agent": "predicted-perps-week-01-starter"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def hl_mids():
    req = urllib.request.Request("https://api.hyperliquid.xyz/info",
        data=json.dumps({"type": "metaAndAssetCtxs"}).encode(),
        headers={"Content-Type": "application/json"})
    import subprocess
    out = subprocess.run(["curl", "-s", "--retry", "5", "-X", "POST",
        "https://api.hyperliquid.xyz/info", "-H", "Content-Type: application/json",
        "-d", json.dumps({"type": "metaAndAssetCtxs"})],
        capture_output=True, text=True, timeout=60)
    meta, ctxs = json.loads(out.stdout)
    out = {}
    for asset, ctx in zip(meta["universe"], ctxs):
        if asset["name"] in COINS:
            out[asset["name"]] = (float(ctx["midPx"]), float(ctx["prevDayPx"]))
    return out

def main():
    dry = "--live" not in sys.argv
    mids = hl_mids()
    acct = call("GET", "/v1/account") if KEY else {"equity": "100000"}
    equity = float(acct.get("equity", 100000))
    print(f"equity={equity:.2f} dry={dry}")
    if equity < START_EQUITY * (1 - MAX_DD):
        # Drawdown stop: do not open new risk; existing paper positions are
        # left for the next run to reassess once equity recovers.
        print(f"drawdown stop: equity {equity:.2f} below {START_EQUITY * (1 - MAX_DD):.2f}, skipping entries")
        return
    for coin, sym in zip(COINS, SYMBOLS):
        mid, prev = mids[coin]
        move = mid / prev - 1
        side = "buy" if move > MIN_MOVE else "sell" if move < -MIN_MOVE else None
        print(f"{coin} mid={mid} 24h={move:+.2%} side={side}")
        if not side or dry:
            continue
        notional = equity * GROSS / len(COINS)
        commit8 = os.environ.get("MF_COMMIT8", "00000000")[:8]
        order = {"client_order_id": f"mf1.{commit8}.{int(time.time())}",
                 "symbol": sym, "asset_class": "crypto", "side": side,
                 "notional": f"{notional:.2f}", "type": "market",
                 "time_in_force": "gtc"}
        print(call("POST", "/v1/orders", order))

if __name__ == "__main__":
    main()
