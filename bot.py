#!/usr/bin/env python3
"""Momentum paper-trading bot for predicted.gg crypto perps.

Strategy v3 (anti-whipsaw revision after v2 live results):
- Universe: BTC/ETH/SOL/XRP/DOGE perpetuals. AVAX was dropped: every
  AVAX order in v2 was refused with HTTP 422, so it only added noise.
  DOGE orders started being accepted on 2026-12-28, so DOGE stays
  with the smallest cap.
- Signal: 24h momentum from public Hyperliquid mid prices. A symbol
  only gets a target when |24h move| > 0.8% (v2 used 0.4%, which
  traded noise: ~103 orders and ~$203k notional in 10 hours, $91 of
  fees, equity $100,165 -> $99,597). Strength ramps from the 0.8%
  threshold to full size at a 2.6% move.
- Anti-flip guard: closing a position is allowed whenever the signal
  fades, but flipping straight from long to short (or the reverse)
  requires a stronger opposite move (> 1.4%). Weak opposite signals
  only flatten. This is the main whipsaw brake.
- Sizing: per-symbol caps BTC/ETH 9%, SOL 7%, XRP 6%, DOGE 5% of
  equity; total gross capped at 28% (v2: 45%). MPPM at gamma=10
  punishes variance, so gross is roughly halved versus v2's typical
  ~29% while keeping enough exposure to recover above par.
- Execution: position-aware delta rebalancing with a 0.8%-of-equity
  deadband (v2: 0.3%) and partial adjustment: adds/trims trade 60%
  of the delta toward target, exits to a zero target trade in full.
  Intended cadence is hourly; a 24h signal gains nothing from
  15-minute rebalancing.
- Risk: exposure scales down as equity falls (0.7x below $99k,
  0.4x below $98k) and everything flattens below $97k (3% drawdown).
- Robustness: GET requests retry on connection drops; order POSTs
  never retry, so a dropped response cannot double-submit.
Paper only. API key from env PREDICTED_API_KEY, never committed.
"""
import json, os, sys, time, urllib.request

API = "https://api.predicted.gg"
KEY = os.environ.get("PREDICTED_API_KEY", "")
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE"]
SYMBOLS = [f"{c}-PERP.HYPERLIQUID" for c in COINS]
CAPS = {"BTC": 0.09, "ETH": 0.09, "SOL": 0.07, "XRP": 0.06, "DOGE": 0.05}
GROSS = 0.28          # total gross exposure cap, fraction of equity
MIN_MOVE = 0.008      # 24h momentum threshold: trade moves over 0.8%
FULL_MOVE = 0.026     # 24h move at which a symbol reaches its cap
FLIP_MOVE = 0.014     # opposite move needed to flip a position's sign
# DEADBAND: skip rebalances smaller than 0.8% of equity. v2's 0.3%
# deadband at a 15-minute cadence still produced ~2.5 orders per run
# and ~2x equity turnover in 10 hours; fees alone were $91. At an
# hourly cadence with a 0.8% deadband, only genuine signal changes
# trade, and each trade is large enough to matter.
DEADBAND = 0.008      # skip rebalances smaller than 0.8% of equity
PARTIAL = 0.6         # fraction of delta traded for adds/trims
MAX_ORDER = 0.15      # single order cap, fraction of equity
MAX_DD = 0.03         # flatten everything if equity draws down 3%
START_EQUITY = 100000.0  # paper account starting equity

def call(method, path, body=None):
    # Retry GETs only: a dropped POST response may still have been
    # accepted, and resubmitting would double the order.
    attempts = 4 if method == "GET" else 1
    last = None
    for i in range(attempts):
        req = urllib.request.Request(API + path, method=method,
            data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "User-Agent": "predicted-perps-week-01-starter"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as exc:
            last = exc
            if i + 1 < attempts:
                time.sleep(2 * (i + 1))
    raise last

def hl_mids():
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

def target_frac(coin, move, current_value):
    """Signed target exposure fraction for one symbol.

    current_value is the signed market value of the open position;
    a weak signal against it flattens instead of flipping.
    """
    if abs(move) <= MIN_MOVE:
        return 0.0
    strength = min(1.0, (abs(move) - MIN_MOVE) / (FULL_MOVE - MIN_MOVE))
    frac = (1 if move > 0 else -1) * CAPS[coin] * strength
    if current_value and (current_value > 0) != (frac > 0) and abs(move) <= FLIP_MOVE:
        return 0.0
    return frac

def risk_scale(equity):
    if equity < START_EQUITY * (1 - MAX_DD):
        return 0.0
    if equity < 98000:
        return 0.4
    if equity < 99000:
        return 0.7
    return 1.0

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
    scale_risk = risk_scale(equity)
    if scale_risk == 0.0:
        print(f"drawdown stop: equity {equity:.2f} below {START_EQUITY * (1 - MAX_DD):.2f}, flattening targets")
    elif scale_risk < 1.0:
        print(f"de-risk: equity {equity:.2f}, exposure scale {scale_risk}")
    targets = {}
    for coin, sym in zip(COINS, SYMBOLS):
        if coin not in mids:
            continue
        mid, prev = mids[coin]
        move = mid / prev - 1
        current_value = positions.get(sym, 0.0) * mid
        frac = target_frac(coin, move, current_value) * scale_risk
        targets[sym] = (coin, mid, move, frac, current_value)
    gross = sum(abs(t[3]) for t in targets.values())
    scale = min(1.0, GROSS / gross) if gross > 0 else 1.0
    seq = int(time.time())
    for sym, (coin, mid, move, frac, current_value) in targets.items():
        target_value = equity * frac * scale
        delta = target_value - current_value
        # Exits to zero trade in full; adds/trims move part-way so a
        # one-hour signal blip cannot fully reverse the book.
        trade = delta if target_value == 0.0 else delta * PARTIAL
        trade = max(-equity * MAX_ORDER, min(equity * MAX_ORDER, trade))
        print(f"{coin} mid={mid} 24h={move:+.2%} target={target_value:.2f} current={current_value:.2f} delta={delta:.2f} trade={trade:.2f}")
        if dry or abs(trade) < equity * DEADBAND:
            continue
        seq += 1
        commit8 = os.environ.get("MF_COMMIT8", "00000000")[:8]
        order = {"client_order_id": f"mf1.{commit8}.{seq}",
                 "symbol": sym, "asset_class": "crypto",
                 "side": "buy" if trade > 0 else "sell",
                 "notional": f"{abs(trade):.2f}", "type": "market",
                 "time_in_force": "gtc"}
        try:
            print(call("POST", "/v1/orders", order))
        except Exception as exc:
            print(f"{coin} order refused: {exc}")

if __name__ == "__main__":
    main()
