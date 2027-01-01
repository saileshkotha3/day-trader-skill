# trader-in: daily paper-trade scripts (India)

Run by scheduled tasks in the Claude session. Paper only, never places orders.

- `orb_trail_paper.py`: NIFTY 60-min opening-range breakout, ATM weekly option, 1 lot.
  Hard stop 0.3%, breakeven at +0.3%, then 0.3% trailing stop, exit 15:00.
  `signal` / `pnl` / `total` modes. Running total kept in `orb_ledger.json`
  (seeded with the 16 Nov - 11 Dec results: 19 days, 18 trades, 8 winners, +Rs 13,289).
- `weekly_stochrsi.py`: NIFTY weekly Stochastic RSI (14,14,3,3); signal when %K < 5
  (plan: buy NIFTYBEES at next Monday's open, exit +10% / -10% / 8 weeks).

Kite candle files go in `kite/` (not committed).
Rebuilt on 15 Dec 2026 after the originals were lost in a container reset; checked against the
10 and 11 Dec trades and the 27 Nov - 11 Dec weekly readings.
