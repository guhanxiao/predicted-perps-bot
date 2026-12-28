# predicted-perps-bot

Momentum paper-trading bot for predicted.gg crypto perpetuals (make.fun predicted-perps-week-01). Five symbols (BTC/ETH/SOL/XRP/DOGE), 0.8% 24h momentum threshold with strength-weighted targets (max 9% equity each, 28% gross cap), anti-flip guard (1.4% opposite move to reverse), position-aware delta rebalancing hourly with partial adjustment, exposure scaled down as equity falls, flatten on 3% drawdown. Paper only, no real money.

Run: `PREDICTED_API_KEY=... python3 bot.py --live` (dry-run without --live).

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/guhanxiao/predicted-perps-bot/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/guhanxiao/predicted-perps-bot/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
