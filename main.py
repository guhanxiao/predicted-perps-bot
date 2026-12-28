"""Entry point for the predicted-perps-week-01 paper-trading bot.

Two modes, chosen by environment so the same file works in both places:

* Sandbox (make.fun program/v1): no network, no secrets. We only prove the
  entry is well formed by copying PREDICTED.json to the output directory and
  sanity-checking the strategy parameters in bot.py import cleanly.
* Live (our own infrastructure): when PREDICTED_API_KEY is set and --live is
  passed, delegate to bot.main(), which reads Hyperliquid mids, applies the
  24h momentum filter and places small paper orders on predicted.gg.

Strategy recap (see bot.py): five perpetuals (BTC/ETH/SOL/XRP/DOGE),
trade when the 24h move exceeds 0.8% with strength-weighted targets up to
9% of equity per symbol, total gross capped at 28%, an anti-flip guard
that needs a 1.4% opposite move to reverse a position, position-aware
delta rebalancing hourly with partial adjustment, exposure scaled down
as equity falls and flattened on a 3% drawdown. Paper money only; the
API key comes from the environment and is never committed.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path


def sandbox_copy() -> int:
    """Copy PREDICTED.json from the repo root to the sandbox output dir."""
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    dst = output_dir / "PREDICTED.json"
    try:
        payload = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"PREDICTED.json unreadable in {bot_dir}: {exc}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict) or not payload:
        print("PREDICTED.json is empty or not an object", file=sys.stderr)
        return 1
    shutil.copyfile(src, dst)
    print(f"copied PREDICTED.json ({len(payload)} keys) to {dst}")
    return 0


def check_strategy_params() -> None:
    """Fail fast in the sandbox if bot.py parameters drift out of bounds."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bot

    assert 0 < bot.GROSS <= 1.0, "gross exposure cap too large"
    assert bot.CAPS and all(0 < c <= 0.25 for c in bot.CAPS.values()), "per-symbol cap too large"
    assert 0 < bot.MIN_MOVE < bot.FULL_MOVE < 0.10, "momentum thresholds out of range"
    assert 0 < bot.MAX_DD < 0.25, "drawdown stop out of range"
    assert len(bot.SYMBOLS) == len(bot.COINS) >= 3, "universe mismatch"
    # DEADBAND must stay positive (else hourly checks churn on noise) yet
    # well below a full per-symbol target (else real rebalances get skipped).
    assert 0 < bot.DEADBAND < min(bot.CAPS.values()), "deadband out of range"
    assert bot.MIN_MOVE < bot.FLIP_MOVE < bot.FULL_MOVE, "flip guard out of range"


def main() -> int:
    check_strategy_params()
    if "--live" in sys.argv and os.environ.get("PREDICTED_API_KEY"):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import bot

        bot.main()
        return 0
    return sandbox_copy()


if __name__ == "__main__":
    raise SystemExit(main())
