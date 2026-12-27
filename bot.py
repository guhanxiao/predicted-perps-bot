#!/usr/bin/env python3
"""Aggressive momentum paper-trading bot for predicted.gg crypto perps.

Strategy v2 (user asked for less conservative, check every 15 minutes):
- Universe: BTC/ETH/SOL/XRP/DOGE/AVAX perpetuals (Hyperliquid symbols).
- Signal: 24h momentum from public Hyperliquid mid prices; trade when
  |24h move| > 0.4%, direction follows the move (long strength, short weakness).
- Sizing: strength-weighted target per symbol, up to 12% of equity each,
  total gross capped at 45% of equity. Position-aware: each run only trades
  the delta between current position value and target, with a 0.3%-of-equity
  deadband so 15-minute checks do not churn on noise.
- Risk: hard stop flattens all targets to zero if equity drawdown > 6%.
- Goal: enough fills (>=10) and positive MPPM; variance is accepted but
  capped by the gross limit and drawdown stop.
Paper only. API key from env PREDICTED_API_KEY, never committed.
"""
import json, os, sys, time, urllib.request

API = "https://api.predicted.gg"
KEY = os.environ.get("PREDICTED_API_KEY", "")
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "AVAX"]
SYMBOLS = [f"{c}-PERP.HYPERLIQUID" for c in COINS]
GROSS = 0.45          # total gross exposure cap, fraction of equity
PER_SYMBOL = 0.12     # max target per symbol, fraction of equity
MIN_MOVE = 0.004      # 24h momentum threshold: trade moves over 0.4%
FULL_MOVE = 0.02      # 24h move at which a symbol reaches full target size
# DEADBAND: skip rebalances smaller than 0.3% of equity. Rationale: at a
# 15-minute check cadence, mid-price jitter moves each target by roughly
# that much between runs even when the 24h signal is unchanged; without a
# deadband the bot would churn tiny delta orders every quarter hour,
# burning fills on noise instead of signal. 0.3% (~$300 on $100k) is well
# below a full per-symbol target (12%) yet above typical 15-minute drift,
# so genuine signal changes still rebalance promptly while noise does not.
DEADBAND = 0.003      # skip rebalances smaller than 0.3% of equity
MAX_DD = 0.06         # flatten everything if equity draws down 6% from start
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
    meta = ctxs = None
    for _ in range(5):
        out = subprocess.run(["curl", "-s", "-X", "POST",
            "https://api.hyperliquid.xyz/info", "-H", "Content-Type: application/json",
            "-d", json.dumps({"type": "metaAndAssetCtxs"})],
            capture_output=True, text=True, timeout=60)
        try:
            meta, ctxs = json.loads(out.stdout)
            break
        except (json.JSONDecodeError, ValueError):
            time.sleep(2)
    if meta is None:
        raise RuntimeError("Hyperliquid price fetch failed after retries")
    out = {}
    for asset, ctx in zip(meta["universe"], ctxs):
        if asset["name"] in COINS:
            out[asset["name"]] = (float(ctx["midPx"]), float(ctx["prevDayPx"]))
    return out

def target_frac(move):
    """Signed target exposure fraction for one symbol from its 24h move."""
    if abs(move) <= MIN_MOVE:
        return 0.0
    strength = min(1.0, abs(move) / FULL_MOVE)
    return (1 if move > 0 else -1) * PER_SYMBOL * strength

def main():
    dry = "--live" not in sys.argv
    mids = hl_mids()
    acct = call("GET", "/v1/account") if KEY else {"equity": "100000"}
    equity = float(acct.get("equity", 100000))
    positions = {}
    if KEY:
        for item in call("GET", "/v1/positions").get("items", []):
            positions[str(item["symbol"])] = float(item.get("qty") or 0.0)
    print(f"equity={equity:.2f} dry={dry} positions={positions}")
    stopped = equity < START_EQUITY * (1 - MAX_DD)
    if stopped:
        print(f"drawdown stop: equity {equity:.2f} below {START_EQUITY * (1 - MAX_DD):.2f}, flattening targets")
    # First pass: raw targets, then scale down if gross cap is exceeded.
    targets = {}
    for coin, sym in zip(COINS, SYMBOLS):
        if coin not in mids:
            continue
        mid, prev = mids[coin]
        move = mid / prev - 1
        targets[sym] = (coin, mid, move, 0.0 if stopped else target_frac(move))
    gross = sum(abs(t[3]) for t in targets.values())
    scale = min(1.0, GROSS / gross) if gross > 0 else 1.0
    seq = int(time.time())
    for sym, (coin, mid, move, frac) in targets.items():
        target_value = equity * frac * scale
        current_value = positions.get(sym, 0.0) * mid
        delta = target_value - current_value
        print(f"{coin} mid={mid} 24h={move:+.2%} target={target_value:.2f} current={current_value:.2f} delta={delta:.2f}")
        if dry or abs(delta) < equity * DEADBAND:
            continue
        seq += 1
        commit8 = os.environ.get("MF_COMMIT8", "00000000")[:8]
        order = {"client_order_id": f"mf1.{commit8}.{seq}",
                 "symbol": sym, "asset_class": "crypto",
                 "side": "buy" if delta > 0 else "sell",
                 "notional": f"{abs(delta):.2f}", "type": "market",
                 "time_in_force": "gtc"}
        try:
            print(call("POST", "/v1/orders", order))
        except Exception as exc:
            print(f"{coin} order refused: {exc}")

if __name__ == "__main__":
    main()
