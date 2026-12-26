# TradeBot: NIFTY 4-rule paper trader, run on your PC, controlled from Telegram

Paper trading only. It never places an order. Not investment advice.

## What it does
- **Live paper trading** of the 4-rule pattern (09:20 to 12:00, flat by 12:15), with Telegram alerts for every signal ON/OFF, entry and exit.
- **/signal**: "call, put or no trade" right now.
- **/backtest 2026-11-01 2026-11-27**: replays any date range on real Kite 1-min candles and sends you the Excel.
- **Send a statement CSV** to the bot and it replies with the daily review scorecard (corrected 2026 charges).
- **/login**: Kite sign-in link in Telegram. Tap it, log in with Zerodha, done.

## Rules (v2, with the modifications)
| Rule | Setting (config.json) |
|---|---|
| Trend: 4+ of 6 checks agree (RSI, MACD 5m, DI, EMA21, Supertrend, MACD 15m) | `min_align` 4 |
| StochRSI 5-min 40-80 in trade direction | `stoch_low` 40, `stoch_high` 80 |
| ATM weekly option, never the same-day-expiry contract | `skip_expiry_day` true |
| Entries 09:20-12:00, flat by 12:15 | `first_entry`, `last_entry`, `flat_by` |
| Entry: option breaks its previous 1-min high; one entry per signal | built in |
| Stop -6 pts; stop to entry once +5; book half at +9; runner exits when the signal turns off | `stop_pts`, `be_trigger_pts`, `target_pts`, `runner` |
| Size from risk: 2% of capital per trade -> 5 lots on Rs 1 lakh (never more premium than capital) | `capital`, `risk_per_trade_pct`, `max_lots` |
| Max 5 trades a day; stop for the day at -4.5% of capital (Rs 4,500) | `max_trades_per_day`, `daily_loss_pct` |
| Charges at 2026 rates (STT 0.15% sell, NSE 0.03553%, GST, stamp, Rs 20/order) + 0.5 slippage | `slippage` |

## Stock swing desk (stock_swing.py)
Daily swing trades in NIFTY 500 stocks (setting `sw_universe`; stocks under Rs `sw_min_turnover_cr` 5 crore a day skipped), paper only (delivery-style, held days to weeks). Reports go to the same Telegram chat.
- **Evening scan** runs by itself after the close (`sw_auto_scan` true, `sw_scan_time` 15:50) or on demand with **/swing**:
  today's breakouts, the watchlist (stocks passing Monthly + Weekly + Daily filters, VCP first, with buy-above pivot and stop),
  swing paper buys/sells and open positions. Ledger: `data/swing_paper.json`, closed trades: `data/swing_paper_trades.csv`.
- **/swingtest** (or `stock_swing_test.bat`): 8-year backtest layer by layer, Telegram summary + `data/stock_swing_test.xlsx`.
- Layers: Monthly RSI>55 & >10-month SMA | Weekly RSI>55, ADX>20, +DI>-DI, >30-week SMA | Daily Minervini trend template +
  RSI>50 | VCP (3 shrinking ranges, last <=10%, volume dry-up). Entry: close > 20-day high on 1.5x volume.
  Exit: 10-day-low stop (max 8%), close below 21-EMA after day 5, or 40 days. 0.25% charges.
- Paper rule = breakout + VCP + Daily (best in the 2018-2026 test; weak in 2025-26), and only when NIFTY 50 closes above
  its 50-day average (`sw_nifty_filter`, on by default; Settings button). Size: `sw_risk_pct` (1%) of `capital`
  at risk to the stop, max 25% of capital per stock.
- **Evening report layout** (separate Telegram messages): summary + paper positions; **(1) EARLY WATCH** (each setup with
  buy-above, stop, RSI, news and the last block deal); **(2) BLOCK DEALS** (stocks with big investor block buying: deal
  details, news and an entry check READY / ON WATCH / WAIT / AVOID with the 10 indicator checks); then today's breakouts and
  the watchlist.
- **EARLY BREAKOUT alerts** (`sw_early_alerts`, on): the evening scan saves the next session's setups (VCP + Daily trend +
  RSI > 55, NIFTY above its 50-day average) to `data/swing_watch.json`. From 09:30 to 15:15, every `sw_early_every` (15) minutes,
  the bot checks live quotes and alerts when a stock crosses its pivot (20-day high) with volume on pace for 1.5x normal and an
  open no more than 3% above the pivot. With `sw_early_paper` on it also paper-buys at that price (then evening close-buys are
  off). 2019-2026 test: early entry +2.6%/trade vs +1.8% buying at the close; without the volume surge it was only +1.1%.
- **News check** (`sw_news`, on; `swing_news.py`): for the EARLY WATCH list and today's breakouts the evening scan reads the
  last 7 days of Google News (India) headlines and NSE company filings, scores each headline positive/negative by keywords
  (orders, profit up, upgrades, approvals vs losses, downgrades, SEBI/probes, resignations, pledges, promoter selling...)
  and flags upcoming results/board meetings. The verdict (POSITIVE / NEGATIVE / MIXED / QUIET) and top headlines appear in the
  report and in each early alert. `sw_news_veto` (off by default) skips the paper buy when news is NEGATIVE.
  News is information only: it is not backtested. Test one stock: `python swing_news.py NEULANDLAB "Neuland Laboratories"`.
- **Block deals** (`sw_deals`, on; `swing_deals.py`; bulk deals only if `sw_deal_kinds` = all): NSE block deals of the last
  30 days are shown under every breakout, EARLY WATCH stock and early alert (net investor buy/sell in Rs crore; same-day
  buy+sell round trips ignored), and every EARLY WATCH stock gets a **"Last block deal"** note (date, days ago, buyer/seller,
  Rs crore, price; up to 365 days back). Today's NSE file is archived in `data/deals/`, so history builds up even if NSE's
  history page is blocked. **BLOCK DEAL WATCH**: every stock with net investor buying >= `sw_deal_min_cr` (Rs 25 cr) in the
  last 10 days gets the indicator panel (Daily/Weekly/Monthly trend, VCP, RSI>55, ADX>20 with +DI leading, MACD rising,
  StochRSI rising, volume dry-up, price vs average deal price). Only those with Daily trend + RSI>55 (and liquid) join the
  EARLY WATCH, marked [deal]; the rest are listed with their failed checks. Not backtested.
- **Retest buy** (`sw_retest_paper`, on): a second chance after a breakout + VCP + Daily: within 5 sessions, a day that
  dips to within 1% of the breakout level and CLOSES back above it is paper-bought at the close with the normal stop.
  2019-2026 test: +2.1% to +2.7%/trade, 46-47% win, vs +1.9% to +2.4% buying the breakout close. Shown as "RETEST BUYS
  today" in the evening report; every breakout line shows its level, retest zone and SL. Selling just because the price
  closed back under the breakout level tested WORSE (+1.0%/trade), so the bot keeps the 10-day-low stop (max 8%).
- **Entry rule = your NIFTY options entry** (`sw_entry_style` "option", default from 07-Dec-2026; Settings button "Early alert
  entry rule"): on the stock's own 5-min chart, 4 of 6 checks (RSI>50, MACD 5m>0, +DI>-DI, close>21-EMA, Supertrend up,
  MACD 15m>0) + StochRSI 40-80, a 5-min close above the breakout level (opening no more than 3% above it), then a break of
  that 5-min bar's high; never more than 2% above the trigger. The bot checks every 5 min (09:20-15:00) and replays all of
  today's completed bars, so a signal between two checks is not missed. Stops and exits stay the tested swing exits.
  **Intraday retest**: breakouts (+ VCP + Daily) of the last 5 sessions are saved as RETEST WATCH; if one dips to within 1%
  of its level and the options rule triggers back above it, the bot alerts + paper-buys right away (the close-based
  retest remains as a fallback). Other styles: `option+volume` (also needs volume on pace for 1.5x) and `volume` (the
  earlier tested rule). **/entrytest** compares them on 4 years of breakout days (5-min bars cached in `data/intraday5`);
  the options trigger itself is not yet backtested at scale - run it once and check.
- **Simple messages**: `/plan RBLBANK` now answers in plain words - BUY NOW / GET READY / WAIT / WATCH / DON'T BUY,
  why, the buy price or zone, stop-loss, when to sell, what to do if you already hold it, quality grade and 5 checks.
  `/plan RBLBANK full` shows the full scorecard. `/plan RBLBANK 04-12-2026` shows the status as it was at that
  day's close (daily rules only, no live 5-min data) plus WHAT HAPPENED NEXT: price after 5/10/20 days, highest/lowest
  in the next 40 days, and the result if bought at that close and sold by the tested rules. BUY alerts start with a short headline (stock, price, why, stop-loss,
  grade); the details follow after "---details---".
- **WhatsApp BUY alerts** (`notify.py`, CallMeBot, free): save +34 644 71 81 99 in contacts, send it on WhatsApp
  "I allow callmebot to send me messages", put the apikey it replies with in config.json (`whatsapp_alerts: true`,
  `whatsapp_phone: "+91..."`, `whatsapp_apikey`), restart, send `/whatsapptest`. Only the short headline of the
  intraday BUY / pullback-BUY alerts goes to WhatsApp; Telegram keeps everything. Keep config.json private.
- **New listings** (under 300 trading days): /plan shows an info card instead of "no plan" - days since listing,
  first close / high / low since listing, price vs 20/50/100-day avg, 20-day breakout level and volume, an
  "IPO base breakout" note when price is above its highest price since listing, a 10-day-low stop idea, company
  check and pattern; with a date also WHAT HAPPENED NEXT. Info only: the tested rules need 300+ days.
- **Entry test result (/entrytest, 2022-2026, 391 NIFTY 500 stocks, ~2,850 breakout days)**: options rules + volume on
  pace >= 1.5x (C) +3.46%/trade, 44% win, profit factor 2.22 (764 trades); volume only (A) +2.91%, PF 2.00 (1,155);
  options only (B) +2.11%, PF 1.75 (1,743) - its extra trades without a volume surge averaged only +0.8%. Default is
  now sw_entry_style = option+volume (live alerts and the /plan 5-min check).
- **QUICK paper book** (`quick.py`, `/quick on`): every minute 09:20-15:29 (entries until 15:20; CNC exits until 15:25); 1-3 minute burst: day +1-6%, above VWAP, price up in 2 of
  the last 3 minutes, 3-min volume 2x+ normal, buyers >= 1.1x sellers, and ROOM: no resistance (yesterday's high,
  20-day high, 52-week high) within +qp_target% (new highs = open). Paper buy at once; qp_mode nextday (default): NO stop; from +qp_trail_start (1%) a qp_trail (1%) trailing stop
  under the highest price (no fixed target), else sold tomorrow 15:25 (0.25%; qp_trail 0 = +2% target instead) - history for movers (uptrend + NIFTY ok): +1% target 66% hit +0.12%/trade, +2% 38% hit
  +0.07%, 1 in 20 trades -3% or worse, worst -9 to -14%; qp_mode cnc (+2%/-1%, max 5 sessions) or intraday (out 15:15); Rs 50,000 in 5 slots; one
  trade per share per day. /quick, /quick why SYMBOL, /quick off | reset | mode | target | stop. Runs next to PRESSURE.
- **PRESSURE paper book** (`pressure.py`, `/pressure on`): live, every minute 09:20-15:25, one quote call for the liquid
  NIFTY 500 shares. Signal: day +1-6%, above VWAP, price higher in 4 of the last 5 minutes, last 3 one-minute volumes
  rising, 5-min volume 3x+ normal, pending buy quantity >= 1.2x sell quantity. Waits pp_wait (5) min: buys only if higher
  and never below the signal price. Exit: trailing stop pp_trail (2%) under the highest price; pp_mode cnc (trail runs
  up to 10 sessions, 0.25%) or intraday (also out at 15:15, 0.08%). Rs pp_capital (50,000) in pp_max_pos (5) equal slots.
  Telegram message on every paper buy/sell; /pressure = book, P&L, win rate; every signal is logged in
  data/pressure_signals.csv. /pressure off | reset | mode cnc|intraday | trail 2 | wait 5 | capital 50000.
- **Intraday movers** (`intraday.py`): `/movers` = strongest liquid NIFTY 500 shares now (one quote call): up 1.5-6%,
  above VWAP, top 30% of today's range, volume on pace 2x+, Rs 20 cr+/day; BUY above today's high, stop = higher of
  VWAP and -1%, targets +1% / +2%, square off 15:15; sector % today. `/movers auto on 15` repeats every 5-30 min
  (09:30-14:30) with only NEW names (settings intraday_movers, intraday_every; off by default). `/movertest` = the
  same rule on ~90 days of 5-min data vs a no-filter baseline, 0.08% costs, by check time.
  RESULT (436 shares, 41 days, 427 trades): hold to 15:15 with stop VWAP/-1% +0.114%/trade (43% win), +2% target
  +0.077%, +1.5% +0.038%, +1% target -0.020%, +1%/-0.5% -0.119%; baseline (no mover filter) -0.06% to -0.13% for every
  exit; 19/41 days positive. The filter helps, but the edge is thin: watch / paper only. /movers now shows
  "no fixed target: hold to 15:15" (tested best).
  CNC (delivery) version: `/movertest cnc` (NIFTY 500, 7 years, daily proxy, 0.25% costs). RESULT (471 shares, ~9,700
  mover days): uptrend + NIFTY > 50-day with swing exits +2.70%/trade (40% win, 16.7 days); uptrend +2.26%; all +1.72%;
  downtrend +0.87%. Short holds (uptrend + NIFTY ok): next day +0.13%, 3 days +0.36%, 5 days +0.79%; +2%/-2% -0.08%,
  +3%/-3% +0.07%, +5%/-3% +0.27%.
  `/movertest wait`: mover signal, then WAIT 15 min (3 five-min bars) for a confirmation - price up 0.3%+ and above VWAP /
  no dip below the signal price / new day high / up + no dip + rising volume - buy at that close, sell at +1% / +1.5% /
  +2% with a -0.75% to -1.5% stop; INTRADAY (square off 15:15, 0.08%) and CNC (carry up to 5 sessions, 0.25%) vs no wait.
  `/movertest volume`: VOLUME SURGE = 3 five-min bars with rising volume, each 1.5x+ the normal for that time of day
  (2.5x+ together), 3 green bars with rising closes, above VWAP, day +0.5% to +6%, 09:35-14:00 -> same confirmations and
  exits, vs PRICE UP ONLY (same pattern without the volume rule), plus results by hour. News cannot be backtested (no
  timestamped news archive); swing_news.py can be added as a live filter if the volume rule tests well.
  `/movertest minute`: 1-minute BUYING PRESSURE on the top 200 liquid shares (~30 days of 1-min data): mover (day +1-6%,
  above VWAP) + last 5 minutes 4+ green candles, rising closes, last 3 volumes rising, 5-min volume 3x+ normal; buy now or
  after a 5-min wait (higher, no dip); exit by a trailing stop 1 / 1.5 / 2% from the highest price (intraday out by
  15:15; CNC trail runs up to 10 sessions) vs MOVER ONLY. Buy-vs-sell order volume exists only live (Kite quote).
  `/movertest stoch`: NIFTY 500 shares priced Rs 100-150 (Rs 5 cr+/day), 1-minute chart 09:20-14:45: RSI(14) > 50 and
  Stochastic (14,3,3) %K crosses above %D from below 20 / 30 / 50 (plus a no-RSI version) -> buy at that close; sell at
  +1 / +1.5 / +2%, stop -1%, else 15:15; 0.08% costs; shows target / stop / 15:15 shares, trades per day, positive days. /movers tags each name "uptrend (CNC ok)" or "NO uptrend (skip for CNC)".
- **/sectors** (`sectors.py`): 28 NSE sector indices from Kite - today, 1 week, 1 month, 3 months, 1-month strength vs
  NIFTY, above/below 50- and 200-day avg; STRONG (beats NIFTY by 2%+ in a month and above 50-day) / NEUTRAL / WEAK.
  Sort: /sectors today | 1w | 3m. A second message lists the top 3 moving shares (and the weakest) inside each sector for
  the same period (NIFTY 500 members by Industry; banks split PSU / private; live price vs saved daily closes).
  Every /plan and BUY alert gets a line "Sector: Auto STRONG (1M +3.2% vs NIFTY ...)"
  (stock -> sector from the NIFTY 500 list's Industry column, banks and defence overridden). Info only, not backtested.
- **/stochrsi** (`stochrsi.py`): StochRSI dip in leaders, 1-2 week swing ideas. Above rising 200-day avg + 3-month
  return > 15% + StochRSI %K (14,14,3,3) < 20 + Rs 5 cr/day traded. Test (122 shares, 2019-26, buy next open, 0.2% costs):
  hold 10 sessions +1.02% avg, 54% win vs +0.47% for any trending share; StochRSI < 20 alone added almost nothing;
  a -5% stop made it worse. `/stochrsi test` re-runs the test on the NIFTY 500.
- **/blockstudy** (`block_study.py`): every block-deal buyer - NSE CSV exports in data\block_csv (else 5 years from the
  NSE API). `/blockstudy nse 20` (or `all`) downloads up to 20 years from NSE itself; `/blockstudy both 10` = CSVs + NSE,
  duplicates removed. Downloaded 90-day windows are cached in data\deal_history, so a rerun is fast. Same-day round trips dropped; buys matched FIFO with the same buyer's later block SELLS (realised: holding
  days, profit); other buys valued at today's price (days held so far, profit so far); deal prices put on Kite's
  split/bonus-adjusted basis; 3-month and 1-year return after each buy vs NIFTY. Buyer type from the name: DII (MF /
  insurance / EPF / AIF), promoter / group (name match), FII / FPI, broker / prop, bank, individual, corporate.
  Telegram summary + data/block_study.xlsx (Categories, Buyers, Buys, Realised trades, Skipped).
- **Big moves** (`bigmove.py`): `/bigtest` tests on NIFTY 500 (7 years, every 5th day) which conditions came before
  +20% / +30% in the next 80 trading days (~4 months) and how often +20% was touched before -10%, vs the baseline
  (any stock, any day), with both halves of the period: uptrend, strict trend, near 52-week high, RS top 20/10% (6-month
  return rank), 3-month momentum, breakout, all-time-high close on volume, VCP, monthly trend, NIFTY filter and
  LEADER combinations. Excel data/bigmove_test.xlsx.
  RESULT (NIFTY 500, 116k stock-days 2019-2026): any stock +20% in 80 days 25%; RS top 10% 32.5%; 3-month momentum
  +20% 31.9%; strict trend + RS top 20% + breakout 32.6% (+20% before -10%: 43% vs 35%); LEADER + ATH/breakout 31-31.5%;
  VCP alone 22% (worse than any stock); near-52w-high alone 27%. Same in both halves. Good years 2021/2023, weak
  2022/2024/2025. `/bigmove` (tuned to this): ENTRY TODAY = uptrend + RS top 20% + breakout or all-time-high close
  on 1.5x volume; LEADERS TO WATCH = uptrend + RS top 10%; ranked by RS.
  The evening scan adds a "BIG MOVE - ENTRY TODAY" block (setting sw_bigmove; WhatsApp gets the names). /bigtest also
  compares 7 ways to SELL these entries (+20%/-10%, +30%/-10%, +20%/-8%, swing exits, close below 50-day, 10% trail,
  hold 80 days with -10% stop). NIFTY 500 RESULT (about 3,600 entries 2020-2026): hold 80 days with -10% stop +7.74%/trade
  (40% win, 46 days, positive every year), close below 50-day +6.35% (35 days), 10% trail +5.04% (45% win), +30%/-10%
  +4.17%, +20%/-10% +3.13%, swing exits +2.65%, +20%/-8% +2.58%. -> BIG MOVE plan = stop -10%, no target, sell after
  80 trading days. The scan paper-buys BIG MOVE entries (when NIFTY > 50-day) in a separate BIG MOVE book with that
  exit (setting sw_bigmove_paper); /swingpaper shows it. `/swingpaper off` stops all new swing paper buys (alerts and
  watchlists still come, open positions keep their exits); `/swingpaper on` restarts (setting sw_paper_on).
- **/update** (`self_update.bat`): from Telegram, the bot downloads the latest code of this branch from GitHub
  (needs Git on the PC, as update_from_github.bat), keeps config.json and data\, runs the self-check, restarts and
  reports "Updated to: <version>" plus any FIX lines. If nothing arrives in 5 minutes run update_from_github.bat.
- **/tipchannel add @name** (remove / list): edits tip_channels in config.json from Telegram and restarts the reader.
- **Channel tips** (`tips.py`, `channel_reader.py`): FORWARD any channel post to the bot (or `/tip <text>`); with the
  optional auto-reader (logged in as your own Telegram account, read only; setup at the top of channel_reader.py,
  config `tip_reader`, `tip_channels`, `tg_api_id`, `tg_api_hash`) every new post of those channels is read
  automatically. Shares are found by NSE symbol in CAPITALS, #symbol / $symbol, or the full company name. For each:
  the simple /plan is sent, the tip is recorded with the price at that moment (and SL/target if written), and if our
  trend rule allows a buy setup it is watched 14 days - BUY ALERT only if it crosses its breakout level with the
  5-min signal (no paper buy). `/tips` = results per channel after 1/2/10/20/25/30/40 trading days vs NIFTY (and if sold by our swing rules), best/worst move, SL or
  target hit first, plus the channel's STYLE: what setup each tip was in (falling stock / chase after a 20%+ month /
  at a breakout / just under / pullback) and how each kind did, the move and volume spike before the post (late / pump
  warning), and our-rules-agree vs not. `/tipchannels` (or /tipschannels) = reader status. `/tipchannel backfill 60` loads the last
  60 days of the channels' posts once (priced at that day's close, no plan messages, no live watch) so /tips can judge a
  channel at once. data/tg_user.session = access to your Telegram account: never share.
- **/m17** (`m17paper.py`): **live M17 paper book**, on by default (setting `m17_on`).
  - Every weekday it trades the improved minute-17 NIFTY options rule on paper with live Kite prices, 10 lots.
  - Checks at 10:32, 11:02 … 15:02. It needs CALL/PUT agreement on the 30-min, 15-min and 1-min candles,
    and a move of at least 10 points.
  - Stop -3%; once +10% the stop trails 5% under the top; time exit 60 min after the 30-min candle; out by 15:15.
  - Skips expiry days and days after an India VIX close of 16-18.
  - Telegram messages: the day's status at 09:16, then every paper BUY and SELL with P&L after charges.
  - `/m17` shows the book: open position, win rate, total, month by month.
  - Change settings with `/m17 off | on | reset | lots 5 | stop 3 | trail 5 | trailstart 10 | move 10 | vix 16-18 | vix none`.
  - Every check is logged to `data/m17_signals.csv`. Paper only - it never places an order.
- **/t88** (`t88paper.py`): **forward test of your "88% trades"**, on by default (setting `t88_on`). From your virtual trades
  (25 Nov - 14 Dec), the 25 trades where the 4-rule signal was ON, entry was 09:20-12:00 and the contract was not the
  same-day expiry won 88% (+Rs 97,861). As a fixed rule over one year (modelled option prices) they LOST: about -Rs 8.1L
  at 10 lots with a +3/-6 exit. This book checks that on live Kite prices.
  - Signal every minute 09:20-12:00 on completed bars: 5 of 6 checks (`t88_align`) + StochRSI 5m 40-80 in the trade
    direction + NIFTY moved >= 10 pts your way in the last 15 min (`t88_move`) + last 1-min candle your way.
  - One side a day, max 5 trades, 3 min wait after a loss, stop after 3 losses in a row. ATM weekly option, never the
    same-day expiry, 10 lots, buy at LTP + 0.5.
  - Two exits tracked on the same entry: A +3/-6 option pts or 3 min; B +5/-6 or 5 min; both out by 12:15.
  - **C = 30-second entry** (setting `t88_c`, `/t88 c on|off`): same trend rules, but the trigger is the last
    30-SECOND candle closing your way instead of the 1-min candle, with exit A. Kite has no 30-second history, so the
    bot builds these candles from the NIFTY price it reads every 2-3 seconds; C can only be forward tested.
    Book: `data/t88_paper.json`, signal log `data/t88_signals.csv`.
  - `/t88 on | off | reset | c on | c off | lots 10 | target 3 | stop 6 | hold 3 | target2 5 | hold2 5 | align 5 | move 10`
- **/favtrade** (`favtrade.py`): **your 5-minute flow rule as a PAPER book** on live prices (never places an order).
  Only 10:30-13:00 and only when India VIX is 13-15 (`/favtrade vix 13-15`, `vix none` = any). At minute 3 of every
  5 minutes (10:33 ... 12:58) it looks at the last 5 completed 1-min NIFTY candles; if more than
  80% of the points travelled were up it buys the best CE ('good' strike), more than 80% down the best PE.
  10 lots at the ask; exit at +Rs 1000 net after charges (sold at the bid), -Rs 4000 net, or by the end of the entry minute (bought 10:33 -> sold by 10:33:55; `/favtrade hold 1`), or 13:15; one position at
  a time. Telegram message on every buy and sell. One-year backtest (modelled prices): lost in every month
  (~29 trades/day, 56-58% reach +1000 first). `/favtrade on | off | reset | lots 10 | target 1000 | stop 4000 | thr 80`.
- **/greeks, /ce, /pe** (`greeks.py`): **live NIFTY option Greeks and the best strike to buy now**. Uses next week's
  expiry on an expiry day (never the expiring contract). For ATM +-6 strikes it reads live LTP, best bid/ask, volume
  and OI from Kite, works out IV from the price (Black-Scholes) and then delta, gamma, theta and vega.
  "Best" = delta near 0.60, tight bid-ask spread, low theta as % of premium, real volume/OI.
  - Type `good` (or `good ce` / `good pe`): short line with premium (ask) and the amount for `fav_lots` (10) lots, e.g.
    `NIFTY 22 Dec | CE 25700 Rs 181.8 | PE 25750 Rs 150.2` / `10 lots: CE Rs 1,18,170 | PE Rs 97,630`. `/set greeks_amount off` = strikes only.
    Below it: `Last 15 min: 68% up / 32% down (+12 pts)` and the same for 5 min = share of the points NIFTY
    travelled (1-min closes) that were up vs down, plus the net move. The 15-min alert shows the same.
  - `/greeks`: best CE and best PE detail cards.
  - **At minutes 1, 2 and 3 of every 5 minutes, 09:30-15:40** (09:31, 09:32, 09:33, 09:36 ...; on by default): the 'good' line.
    F&O trades till `fo_close` 15:45 (cash market 15:30). `/greeks auto at 1,2,3` (any minutes 0-4), `/greeks auto 15` = once every 15 min instead, `/greeks auto on | off` (or type `alerts on` / `alerts off`). Not sent when there are no live quotes (holiday). `/ce` or `/pe`: one side in detail
    plus the ITM3..OTM2 strike list with Greeks.
  - Each card: LTP, bid/ask/spread, delta (option pts for a 10-pt NIFTY move), gamma, theta per day and per hour,
    vega, IV vs VIX, volume/OI, cost of 1 and 10 lots, -6 stop / +5 target in Rs, break-even points after charges,
    and the bot's 4-rule signal at that moment. Information only - it never places an order.
- **/itm** (`itm_compare.py`): **ITM-2 vs ATM comparison** on the main Put/Call-day paper strategy (`strategy: regime`), on by default (setting `itm_compare`).
  - Every paper buy of the ATM option also buys, on paper, the option 2 strikes in the money (CE: ATM - 100, PE: ATM + 100): same signal, same lots.
  - The ITM trade's stop and trail are the strategy's points x `itm_scale` (default 1.2, so stop 10 -> 12, trail 8 -> 9.6). Signal exits (MACD, dip low, time limit, manual) close both.
  - Each pair is saved to `data/itm_compare.csv`; `/itm` shows trades, win rate, average points and rupees per trade, capital per lot and return on capital for both.
  - `/itm on | off | reset | steps 2 | scale 1.2`. Paper only - judge it after 2-4 weeks.
- **/m17test [days]** (`m17_backtest.py`): backtests the NIFTY 30-min "minute-17" options rule on Kite 1-min data
  (default 365 days).
  - Check at minute 17 of each 30-min candle. The **first check is 10:32**, so there are no trades before 10:15.
  - CE if the 30-min candle so far, its first 15 minutes and the last 1-min candle are all up; PE if all down.
  - Buys the ATM weekly option, 10 lots. Exit at +5%, -3% or the end of the 30-min candle.
  - No trades on expiry day, or when the previous day's India VIX closed between 16 and 18.
  - Also reports the IMPROVED version: only if NIFTY moved >= 10 points in the candle so far; no fixed target,
    instead once +10% the stop trails 5% below the high; -3% stop; may hold up to 60 minutes more.
  - It also sweeps targets and stops and sends a trades CSV.
  - Option prices are modelled (Black-Scholes + VIX), so real fills are worse.
  - Also runs on its own: `python m17_backtest.py --help`.
- **/ipotest** (`ipo_test.py`): tests the IPO base breakout on every NSE listing of the last ~5 years (still listed):
  close above the highest price since listing, volume >= 1.5x 20-day avg, Rs 5 cr+/day, 10-300 days after listing,
  normal swing exits. Splits by age, volume 2x, NIFTY filter, first breakout, year. Telegram + data/ipo_test.xlsx.
- **Company check** (`fund.py`, setting `sw_company`): every BUY alert and /plan shows the company's fundamentals
  (Yahoo Finance via `pip install yfinance`, cached 7 days): GOOD / AVERAGE / WEAK from 6 checks - ROE >= 15%,
  debt/equity < 1, profit margin >= 8%, sales growth >= 10%, profit growth >= 10%, profit in every recent quarter -
  plus the last 4-5 quarters of sales and profit, and the RECENT PATTERN (steady uptrend / recovering after a
  correction / downtrend, tight base, big news-type move in the last 10 days, near or far from the 52-week high,
  1/3/6-month return vs NIFTY). Info only: not part of the tested rules.
- **Trend rule** (setting `sw_trend_rule`, /config "Swing trend rule"): `200` (default) = price above a rising
  200-day avg; `strict` = the old price > 50 > 150 > 200, 200 rising, within 25% of the 52-week high, RSI > 50.
  Tested on 35 stocks 2019-2026 (breakouts, NIFTY filter, one trade per stock at a time): strict 906 trades +1.71%/trade;
  200-day rule 1,281 trades +1.62%/trade (the 375 extra trades +1.50%), both 41% win, steady in 2019-22 and 2023-26.
  Example it fixes: DATAPATTNS breakout 27-11-2026 (3.3x volume) was AVOID under strict (50-day under 150-day after a
  correction), +11% by 08-12. The strict trend is still shown as an EXTRA point "Strong trend".
- **POINTS line** (top of /plan full): MUST 5 (trend 50>150>200, NIFTY > 50-day, price above the breakout level,
  buy stage = breakout entry or retest zone (within 1% of the level), 5-min options trigger fired) + EXTRA 7
  (breakout volume >= 1.5x, >= 2x, NIFTY > 20-day, weekly+daily up, 2 of 60/15/5-min up, today's volume on
  pace >= 1x, risk to stop <= 6%). Verdict: a MUST missing -> NO BUY / WAIT (BROKE OUT/EXTENDED: wait for a
  retest); all MUST + EXTRA 5+ STRONG, 3-4 BUY, under 3 WEAK.
  ✅ yes, ❌ no, ➖ needs the live market. Only NIFTY>50d, volume >= 2x and the retest are tested edges.
- **Entry scorecard** (`entry_card.py`, shown first in /plan): (1) INDEX - NIFTY vs its 50-day (required) and 20-day
  average, 5-day change, NIFTY 5-min momentum; (2) STAGE - AVOID / BASE BUILDING / BREAKOUT WATCH / BREAKOUT ENTRY /
  BROKE OUT / RETEST ZONE / EXTENDED; (3) TIMEFRAMES - Monthly, Weekly, Daily, 60-min, 15-min, 5-min: trend, price vs
  20-EMA, RSI, ADX with DI, MACD, Bollinger %B; (4) LEVELS - breakout level, 21-EMA, 50-day, stop, swing-low supports,
  swing-high resistances, 52-week high, round number, R:R; (5) DECISION - ENTER / READY / WAIT / HOLD / AVOID + grade.
  Tested Dec 2026 (313 breakouts + VCP + Daily, 2018-2026): NIFTY > 50-day avg +2.00%/trade vs -0.77% (required);
  breakout volume >= 2x +2.52%/trade, 47% win (grade A) vs +0.87% under 1.5x. RSI range, ADX, MACD, MA stack,
  Bollinger squeeze, weekly/monthly trend and room to resistance did NOT improve results as filters (several made them
  worse), so they are shown for reading the chart but never block an entry. The evening report is grouped the same way:
  INDEX, BREAKOUT WATCHING, RETEST ZONE WATCH, BREAKOUT ENTRIES (grade A/B); early alerts show the grade.
- **Trailing stop** (`sw_trail_pct`, default 2 = your choice; Settings button Off/2/3/5%): once a close is that % above
  the entry, the stop follows the highest close at that distance (never moves down); the 10-day-low stop, the 21-EMA
  exit and the 40-day limit stay. Tested Dec 2026 (265 breakouts + VCP + Daily, NIFTY > 50d): no trail +1.96%/trade
  (43% win, 19 days); trail 2% after +2% +0.69% (59% win, 9 days); trail 5% after +5% +1.63%; trail 2% from day 1
  only +0.22% (normal daily swings hit it). Small fixed targets: +2% +0.15%, +4% +0.74%; half at +4% +1.31%.
- **Two paper books** (Dec 2026): every swing paper buy opens in both the **2% TRAIL** book (trailing stop) and the
  **LET WINNERS RUN** book (10-day-low stop max 8%, close < 21-EMA after day 5, 40 days), each with its own `capital`
  and at most `sw_max_positions` (8) open positions - so you can compare the two exit styles live. Sizing: 1% of capital
  at risk to the stop (stops average ~7%), so a position is ~13% of capital (max 25%); with Rs 1 lakh about 7-8 fit.
  2019-2026 on 87 large caps: ~35 paper-rule trades a year, very uneven (66 in 2021, 7 in 2026); 2.6 open on an average
  day, 8 on busy days, 18 at the peak; no position on 40% of days. NIFTY 500 has ~5x the stocks -> roughly 150-200 trades
  a year in good markets, few in weak ones (the NIFTY filter pauses buys).
- **/swingpaper** and segment \u2462 in the evening report: open swing paper positions (entry, how it was bought,
  live/last price, P&L, stop or TRAIL stop and where the trail starts, days held) and closed-trade stats (win %, average,
  total Rs, exits by reason, last 5). Ledger `data/swing_paper.json`, closed trades `data/swing_paper_trades.csv`.
- **/plan RBLBANK ITC**: for any stock, with the live price (and the options-rule status on the latest 5-min bar: which of
  the 6 checks pass, StochRSI, ON/OFF and the buy trigger price): breakout level (20-day high), status (before breakout /
  broke out / retest zone / retest window over), buy rule, SL (10-day low, max 8%), 52-week-high resistance, exit rules
  (SL / close below the 21-day EMA after day 5 / 40 days) and the last block deal.
- Data is cached in `data/swing_cache/`, so after the first run only new days are downloaded.

## Block deal reports (swing_deals.py)
- **/blockdeals**: the latest session's NSE block deals, grouped by stock: NET BUY / NET SELL / BALANCED (stake changed hands) /
  round trips (traders), each buyer and seller with shares, price and Rs crore, and the current price vs the deal price.
  Sent automatically every weekday morning at `sw_deals_time` (08:30 = the previous session's deals; setting `sw_deals_daily`).
- **/blockweek**: the last 7 days accumulated: net buying and net selling per stock, main parties, price vs average buy,
  biggest parties of the week. Sent automatically every Monday morning with the daily report.
- Bulk deals are included only if `sw_deal_kinds` is "all". Every day's NSE file is archived in `data/deals/`.

## Long-term vision (long_term.py)
- **Your list**: `/lt add ITC RBLBANK`, `/lt remove ITC`, `/lt list` (saved in `data/lt_list.json`; the first report
  remembers the price as your reference, shown later as "since you added").
- **/lt**: the report now (3-6 minutes). Sent automatically every week on `lt_day` at `lt_time` (default Friday 16:30,
  after the close while Kite is still logged in; setting `lt_weekly`). On the other weekdays at the same time the bot only
  sends an **alert when a stock on your list changes zone** into BUY ZONE, TESTING or BROKEN (setting `lt_alerts`).
- Per stock: price vs the 200-day average (and whether it is rising), 52-week high, 1-year return vs NIFTY 50, 3-year
  return, monthly/weekly RSI, a 0-6 score (monthly RSI > 50, month close > 10-month avg, price > 200-day avg, 200-day avg
  rising, beats NIFTY over 1 year, within 25% of the 52-week high), the last block deal and a 7-day news check.
- **Zones**: BUY ZONE (0-8% above a rising 200-day avg), HEALTHY (8-25% above), EXTENDED (> 25% above, wait for a pullback),
  TESTING (just below a rising 200-day avg), BROKEN (below a falling 200-day avg), FLAT (200-day avg not rising).
- **Screen**: NIFTY 500 stocks (liquid) with score 6/6, monthly RSI > 60, beating NIFTY by 10+ points over 1 year,
  3-year return > 0 and in the BUY ZONE or HEALTHY; BUY ZONE first, then by relative strength; top `lt_screen_top` (10).
- **/lttest** (`python long_term.py test`): 8-year backtest on today's NIFTY 500 list, checked at every month-end with the
  same rules (no look-ahead). Part 1 ZONES: what each zone / the screen / score 6/6 returned over the next 3, 6 and 12
  months, and vs NIFTY. Part 2 PORTFOLIOS (10 equal slots, buy screen picks, BUY ZONE first, 0.25% charges): hold until
  BROKEN / sell below the 200-day avg / sell when score < 4 / hold 12 months / BUY ZONE only / rebalance monthly - CAGR,
  worst fall, trades, win %, months held, each year. Compared with NIFTY 50 and with the YARDSTICK (all stocks of the list
  equally): because of survivorship bias (stocks that left the index are missing) a rule is only useful if it beats the
  yardstick. The first 3 years are warm-up (the screen needs a 3-year return). Excel: Portfolios, Zones, Trades, Monthly returns.
- First test on 113 large caps (2022-2026): the rules gave +15% to +20% a year vs +17.6% for all stocks equally and +8.7%
  for NIFTY 50 - "hold 12 months" was best (+20.1%). Run /lttest on the full NIFTY 500 before trusting the screen.
  Research only - the bot never places orders.

## Deal study (deal_study.py)
**/dealstudy SOCIETE GENERALE** (any client name works, e.g. `/dealstudy GOLDMAN SACHS`): downloads 10 years of NSE block
deals (bulk too with `--bulk` or setting `sw_deal_kinds` = all; 90-day windows, cached in `data/deal_history/`), keeps that client's BUY deals (same-day buy+sell round trips
dropped), and measures the next 3 months (63 trading days) from the next day's open: returns after 5/10/20/40/63 days,
best gain and the day it came, worst drop, a +10% target / -10% stop rule, and NIFTY over the same days.
Telegram summary + `data/deal_study_<client>.xlsx`.
**Strategy test** (in every study): 6 entries (next open; only in a Daily uptrend; wait 10/20 days and buy only above the
deal price; buy the recovery after a 5% dip; buy a 20-day-high breakout after the deal) x 7 exits (+10/-10; hold 40/63
days; -15% stop; +20/-15; +25/-12; 21-EMA trail) x NIFTY filter on/off, ranked by average % per trade, with win rate,
profit factor, holding days and result vs NIFTY. `/dealstudy ALL` runs it on every big investor block buy (>= Rs 25 cr,
round trips excluded) for a large sample: a rule that only works on one client's few deal days is probably luck. Also: `python deal_study.py "SOCIETE GENERALE" --years 10`.

## One-time setup (about 20 minutes)
1. **Python 3.10+** on your PC. In this folder: `pip install -r requirements.txt`
2. **Telegram bot**: in Telegram open **@BotFather** -> `/newbot` -> copy the token.
3. **Kite Connect app**: go to https://developers.kite.trade -> create an app (Zerodha charges for Kite Connect
   with historical data; check the current price there). Copy the **API key** and **API secret**.
   Set the **Redirect URL** to one of:
   - `http://127.0.0.1:5005/kite/callback` if you will log in from the same PC, or
   - `http://<your-pc-name>.<your-tailnet>.ts.net:5005/kite/callback` to log in from your **phone over Tailscale**
     (phone and PC both signed in to Tailscale; MagicDNS on).
   Either way, if the page after login doesn't open, copy its address and send `/token <address>` to the bot.
4. Copy `config.example.json` to `config.json` and fill in the bot token, API key and API secret.
   Keep `config.json` private (it is in .gitignore). Never paste it into a chat.
5. Run `python bot.py` (Windows: double-click `start_bot.bat`). Send `/start` to your bot: it replies
   with your chat id. Put that number in `telegram_chat_ids`, restart the bot. Only listed chats are obeyed.
6. Every morning before 09:15: send `/login`, tap the link, log in. At 08:45 it reminds you if you haven't.

Keep it running: Windows Task Scheduler "At log on" -> `start_bot.bat`, or leave the window open. The PC must be on
and awake 09:15-12:15 for live paper trading.

## Tailscale
Not required. The bot talks to Telegram over the internet and needs no inbound port. Tailscale is only
useful for the Kite login redirect from your phone (step 3), or to SSH into the PC remotely.

## Files
- `bot.py`: Telegram bot + live paper engine + Kite login callback
- `strategy.py`: indicators, 4-rule signal, sizing, charges, stop/breakeven/half/runner management
- `backtest.py`: date-range backtest (`python backtest.py 2026-11-20 2026-11-27` also works without Telegram)
- `kite_io.py`: Kite Connect login, instruments, candles, LTP
- `review.py`: virtual statement scorecard
- `stock_swing.py`: stock swing scan, swing paper ledger and backtest (/swing, /swingtest)
- `data/`: paper_trades.csv, statements, backtest Excel files, today's Kite token

## Known limits
- Kite only serves history for option contracts that have **not expired**. For older days the backtest models
  the option price with Black-Scholes from NIFTY and India VIX and marks those trades `model`. Treat them as estimates.
- Backtests use 1-minute bars. If a stop and a target fall in the same minute, the stop is assumed first.
- Live paper fills are at LTP + 0.5. Real fills can be worse in fast markets.


## Put/Call-day strategy (new, default)
Settings -> Strategy -> "Put/Call day" (or "v6 pattern" for the old one). Button "Today" shows the day type.
- Day type uses TWO rules: (1) NIFTY close vs its 20-day average, (2) stock breadth = weighted % of the top-20 NIFTY stocks above their own 20-day average (PUT if below 50%, setting). Both agree -> that day type; they disagree -> MIXED day: the bot asks you (CALL / PUT / No trade buttons) and does not trade until you choose.
- PUT day = yesterday's NIFTY close below its 20-day average -> failed-rally ATM PE on 1m (first signal only, 09:30-15:10).
- CALL day = otherwise -> ATM CE on dips on 5m/15m (09:20-12:00, flat 12:15).
- Stop -10 option pts, trail 8 once +8, max 2 trades, stop after 2 losses. Trades go to data/regime_trades.csv.
Paper trading only - no orders are ever placed.

## Range bars + CPR in the good alerts and NIFTY charts (`rangebar.py`)
- Good alert / `/chart` text gets a **RANGE BARS** block: the bar now forming, the price where an UP bar finishes
  (green) and where a DOWN bar finishes (red), the last finished bar, and where NIFTY is against today's CPR box.
- NIFTY 1m/5m/15m price panels get the same green/red lines and the pink CPR box (30m: CPR box only).
- `/chart range` (or the **Range** button under a chart) = the range-bar chart itself, like Kite's: range-bar candles
  (the one still forming is faint), Bollinger, EMA 9/21, pink CPR box per day with the pivot in blue, and MACD/ADX/RSI/Stoch
  computed on the bars.
- **Where the range charts show:** main-chat pictures (📈 Chart, good, auto alerts, Live) stay plain candles as before.
  The **SK Live Charts** group (`/view`) gets TWO live pictures: (1) NIFTY 1m/5m/15m/30m candles with the range-bar boxes,
  UP/DOWN lines and CPR, redrawn every `live_view_every` sec (5); (2) the Kite-style range-bar charts, redrawn every
  `live_view_range_every` sec (30; 0 = off). `/chart ranges` still works in the main chat when you type it.
- **Merged view (SK Live Charts picture 1):** NIFTY 1m / 5m / 15m / 30m candle charts also show that timeframe's Kite range bars as
  see-through boxes behind the candles (green = UP bar, red = DOWN bar, dotted grey = the bar still forming), plus its own
  UP/DOWN-bar lines. Each box starts at the candle where the range bar began and ends where it finished. `rangebar_boxes`
  false = lines only. (The first-15-min zone box is hidden on those charts so they stay readable.)
- **CPR on the range-bar charts = Kite's range-chart way** (`rangebar_kite_cpr`, default on): Kite dates each range bar by
  the candle where it STARTED and takes the previous day's high / low / close from those bars, so a bar that began
  yesterday and finished this morning shifts the CPR (18 Dec 5m: Kite 25,575 / 25,615 / 25,655 vs real 25,568 / 25,599 /
  25,631). The bot copies that on range charts (5m within about 2 pts; 30m only roughly). Candle charts and all alerts keep the
  REAL CPR (same as Kite's normal candle charts). `rangebar_kite_cpr` false = real CPR on range charts too.
- `/chart ranges` (button **📊 Range bars 1m 5m 15m 30m** under the Chart picture) = Kite's 1m, 5m, 15m, 30m range charts in
  one 2x2 picture. Kite changes its auto bar size with the timeframe: about 18 / 78 / 100 / 134 pts (settings
  `rangebar1_pts`, `rangebar_pts`, `rangebar15_pts`, `rangebar30_pts`; 0 = auto). `/chart range1|range|range15|range30` = one.
- Auto range size = Kite's own rule (from ChartIQ, the chart library inside Kite): **30 x (highest high - lowest low of the
  last 300 candles of that interval) / height of the price panel in pixels**, so each bar is about 30 px tall on screen.
  That is why 1m, 5m, 15m and 30m differ and change with volatility. `rangebar_panel_px` (default 230, matched your
  screenshots) = your chart's panel height. Bars are built from
  5-minute closes of the last 7 days, so the exact bar edges can differ a little from Kite's if Kite started counting earlier.
- It is a map, not a buy signal: range-bar breaks alone lost money in the 1-year test.
- The RANGE BARS text block in the good message is OFF by default (good message as before): `/set rangebar_alert true` adds it.
  `/set rangebar_chart false` = no range boxes/lines in the SK Live candle picture.

### Fast paper Buy
- Tapping **Buy CE / Buy PE** under a good message now confirms the paper order at once (text with a **💰 Sell #N now**
  button). The live chart with P&L is drawn after, in the background. `/set buy_live_chart false` = confirmation only, no chart.

## Fast paper Buy / Sell (fast button lane)

The bot now listens to Telegram on its own thread. Paper Buy and Sell taps are done at once (about 1 second)
instead of waiting for the charts and other checks in the main loop, which could take 5-15 seconds.

- Buttons handled fast: Buy under a good alert, 💰 Sell #N now, Buy/Sell under the live chart, Trade panel buttons.
- Typed fast commands: `/buyce` (paper buy ATM CE), `/buype` (paper buy ATM PE), `/sell` (paper sell everything open).
  (`/ce` and `/pe` stay the best-option info, as before.)
  Each reply comes as text with its own 💰 Sell button.
- The NIFTY option list is downloaded when the bot starts (not on your first tap), and the Kite login check is
  remembered for 60 seconds.
- Paper only, as always: nothing is sent to Zerodha.

### Live P&L on the buy message

After a fast paper buy (`/buyce`, `/buype`, Buy under a good alert, Buy under the live chart) the buy reply itself is edited
every `pl_every` seconds (default 1 = every second) with the live P&L: net Rs after charges, points, gross, charges and the current bid.
When you sell (button, `/sell`, target/stop, or the square-off: 15:40 normally, 15:25 for a contract expiring that day; F&O trades till 15:45 from 07 Dec 2026) the same message shows the final result.
If the price did not move, that second is skipped (Telegram allows about 1 edit a second). Slower: `/set pl_every 2`.

No chart after a Buy (default): the buy message with the 1-sec P&L is all you get until the trade is closed.
Good alerts are held while a paper trade is open (greeks_hold) and start again after you sell.
Want the live chart after Buy again: `/set buy_live_chart true`.

Buttons instead of typing: the keyboard at the bottom of the chat now has a top row
🟢 Buy CE | 🔴 Buy PE | 💰 Sell all (same as /buyce, /buype, /sell; ATM strike, nearest weekly expiry, man_lots lots).

Good / Chart message: no Buy buttons under it any more (default). It shows only the good CE/PE line, the 10-lot amounts and
Running 15 min / Last 15 min / Last 5 min. Buy with the keyboard's 🟢 Buy CE / 🔴 Buy PE. To get the buttons back:
`/set good_buy_buttons true`.

Which strike the keyboard 🟢 Buy CE / 🔴 Buy PE buys: the good CE / PE worked out AT THE MOMENT YOU TAP (the same
scan as the good message: delta about 0.60, tight spread, volume, OI; usually 1-2 strikes ITM). The prices from that scan
are the fill (ask), so there is no extra price call. If the scan fails, it buys ATM. The reply says which, e.g.
"(good CE right now: ITM2, delta 0.61)". `/set buy_fresh_good false` = always ATM.

## 📊 Web chart - real-time NIFTY chart, also away from home

Tap **📊 Web chart** (or send `/web`). You get two buttons: **Open live chart in Telegram** and **Open in browser**.
- Moves with every tick: Kite's live data stream (WebSocket) pushes NIFTY and your open paper trades' prices
  to the bot; the page gets them at once (up to 4 updates a second).
- 4 charts at once (1m, 5m, 15m, 30m in a 2x2 grid), all moving live; tap 1m / 5m / 15m / 30m for one big chart,
  4 charts to go back (or double-tap a chart). Light mode. Each has candles, EMA 9 / 21, Bollinger 20,2, today's CPR (TC / P / BC) and yesterday's high / low,
  a line at the NIFTY level where you bought each open paper trade, and the same panels as the
  Telegram chart below the price (no volume): MACD 12,26,9, ADX 14 with +DI / -DI, RSI 14 (80/20),
  Stochastics 5,5,5 (70/30) - all live, and its live net P&L at the top.
- Away from home: the bot starts a free Cloudflare quick tunnel (cloudflared, downloaded once into data/,
  about 50 MB) that gives the page a secure https address. The address and its secret key change each time
  the bot starts, so tap 📊 Web chart again after a restart. Don't share the link.
- The page only shows data: it cannot buy or sell.
- If the live stream is down, the page falls back to one price call every few seconds.
- Settings: `web_chart` (true), `web_port` (8050), `web_tunnel` (true; false = only on this PC).

Web chart layout: price on top (only the live price tag on the price scale; CPR, PDH/PDL and your Buy level are lines
without labels - colours in the legend), Bollinger bands solid purple, then bigger MACD, ADX (+DI/-DI), RSI and
Stochastics panels. No volume.

### Good alerts pop up on the live web chart, with paper Buy / Sell
- At the good-alert times (greeks_at, e.g. 09:32, 09:33, 09:37 ...) a card pops up on the chart page (beep + vibrate):
  the good CE / PE line, 10-lot amounts, Running 15 min / Last 15 min / Last 5 min, and two buttons
  🟢 Buy CE <strike> @ price | 🔴 Buy PE <strike> @ price. The card closes by itself after 3 min (or ✕).
- ⭐ Good now (top of the page): the same card at any moment.
- After a Buy: the trade shows at the top with live price and net P&L (from the live stream) and a 💰 Sell button.
  Buy and Sell are also written to your Telegram chat for the record.
- While the chart page is open, the good alerts are NOT sent to Telegram (no double alerts). Close the page and they
  come to Telegram again. `/set web_alerts_only false` = both.
- Paper only, as always: the page never sends anything to Zerodha.
- Bottom bar (always there): 🟢 Buy CE | 🔴 Buy PE (good strike worked out at the tap) | 💰 Sell (shows the live net P&L;
  sells all open paper trades; grey when nothing is open). A second tap within 1.5 sec is ignored (no double buy).

### Away from home with Tailscale (recommended: fixed link, very reliable, free)
1. PC: install Tailscale for Windows (tailscale.com/download), sign in (e.g. with Google).
2. Phone: install the Tailscale app, sign in with the SAME account, switch it ON. Set Android Private DNS back to
   Automatic (a custom Private DNS stops Tailscale names from working).
3. Restart the bot (🔄 Update), tap 📊 Web chart. The bot finds Tailscale by itself (setting web_mode = auto):
   - with HTTPS on your tailnet: https://<pc-name>.<tailnet>.ts.net (opens inside Telegram too)
   - otherwise http://100.x.y.z:8050 (Open in browser); the bot sends the one link that turns HTTPS on.
   Windows may ask to allow Python on the network: choose Allow.
4. The link (and its secret key, data/web_key.txt) stays the same every day: bookmark it.
Without Tailscale signed in, the bot falls back to the Cloudflare quick link. `/set web_mode cloudflare` forces that.

### Your modules (focus mode, from 22 Dec 2026)
Telegram carries only: Block deals, News, VCP, Breakout, EARLY WATCH, Long-term picks (good CE/PE stays on the live chart).
| When | Message |
|---|---|
| 08:30 weekdays | MORNING BRIEF (one message): market news, block deals (Mondays + last 7 days), today's EARLY WATCH (VCP setups, buy-above, stop, news), news on your swing trades / long-term picks. `/brief` = now |
| 09:30-15:15 | BREAKOUT alert the moment an EARLY WATCH stock breaks out (paper buy) |
| every 30 min, 09:15-15:30 | NEWS: only NEW clearly good/bad headlines (or results dates) for your stocks, all in one message. `/news` = now |
| 15:50 | Evening scan: VCP, breakouts, block deal watch, news, swing paper trades -> tomorrow's EARLY WATCH |
| 16:30 | Long-term picks: change alerts (weekly report on lt_day) |
Switched off once (bring any back with `/set name true`): m17_on, t88_on, spikes_on, send_signal_alerts, itm_compare,
intraday_movers, qp_on, pp_on, fav_on. Settings: brief_on, news_alerts, news_every, focus_mode.

### 📋 Modules inbox (unread counts like WhatsApp)
Module messages no longer ring. They wait in a pinned "📋 MODULES" message at the top of the chat:
`💼 Block deals (1)  📰 News (3)  📐 VCP  🚀 Breakouts (1)  👀 Early watch (1)  📈 Long-term`. The counts update
silently (message edits don't ring). Tap a module -> its new messages (nothing new -> the latest again).
Keyboard button 📋 Modules (or /modules) re-sends and pins it. Breakouts still ring at once (push_modules = "breakout";
"" = all silent, "all" = all ring too). modules_inbox false = old behaviour (normal messages).

### 📱 Modules page (interactive, on your web chart link)
`<your Tailscale link>/m?k=...` - open with 📋 Modules on the chart page, or the "📱 Open Modules page" button on the
pinned Telegram message. Tabs per module with green unread badges (read after 2-3 s on the tab), refreshing every 5 s:
- 👀 Early watch: live price, pivot (buy above), % to pivot, stop; tags BROKE OUT / near (within 2%)
- 🚀 Breakouts: stocks that broke out + retest zone; 💼 Block deals: net Rs cr per stock (10 days), price vs buy avg
- 📈 Long-term: added price vs now; 📰 News / 📐 VCP: the messages
- Tap any stock -> daily candle chart (EMA 21/50) with its buy-above, stop, retest, block-buy and long-term levels.

### 📋 Modules app (replaces the tab page)
Home: tiles with unread badges and a live one-line summary - 🌍 Indices, 💼 Block deals, 📰 News, 📐 VCP, 🚀 Breakouts,
👀 Early watch, 📈 Long-term. Tap a tile -> its own screen with live data (prices every 5 s); phone Back works.
- 🌍 Indices: India (NIFTY, Bank NIFTY, Fin NIFTY, Sensex, Midcap, Smallcap, VIX - Kite live), Sectors (best to worst),
  Global (US / Europe / Asia, crude, gold, dollar index, USD/INR, US 10Y - Yahoo Finance public feed, every 60 s)
- 💼 Block deals: latest session deal by deal (buyer/seller, qty, price, Rs cr), net 10 days, net buys, net sells
- 📰 News: your stocks (good / bad filters, tap opens the article), market headlines (every 10 min)
- 📐 VCP: setups with the shrinking swing ranges, volume dry-up, distance to pivot (saved by the 3:50 scan: data/modules_scan.json)
- 🚀 Breakouts: live breakouts today + the last scan's breakouts (grade, volume) + retest zone
- 👀 Early watch / 📈 Long-term: live tables. Each module keeps its message history at the bottom.
Tap any stock or index -> stock screen: price, which modules it is in, daily chart (EMA 21/50 + levels), 30-day block deals, 7-day news.

### Stock / index chart (Kite style)
Tap any stock or index in the Modules app. Timeframes 1m 3m 5m 15m 30m 1h 1D 1W 1M; periods 1D 5D 1M 3M 6M 1Y 3Y 5Y Max
(a period picks a sensible timeframe like Kite; your last choice is remembered). Your indicators: EMA 9/21, Bollinger 20,2,
MACD 12,26,9, ADX 14 (+DI/-DI), RSI 14 (20/80), Stoch 5,5,5 (30/70); bot levels (buy above, stop, retest, block buy, long-term)
as dashed lines. Touch a candle for O H L C V and indicator values. ⛶ = full screen. The last candle refreshes every 10 s
(intraday). Limits (Kite data): 1m back 60 days, 5m 200 days, 15m 400 days, 1h about 3 years, daily/weekly/monthly about 25 years.
Global indices come from Yahoo (1m back 7 days, 5-30m 60 days).
Volume: bars at the bottom of the price pane, each split into BUYERS (green) and SELLERS (red), estimated from where the
candle closes in its range (close at the high = 100% buyers, at the low = 100% sellers; Kite gives no real buy/sell split
per candle). ⚖ Pressure colours candles by that split: dark green >= 65% buyers, light green 50-65, light red 35-50, dark
red < 35. Touch a candle for "Buyers x% / Sellers y%". The bar above the chart is the LIVE order book from Kite: total
pending bids vs asks right now (refreshes every 10 s).

### Support / resistance and fake-breakout check
- Stock charts: S/R button = nearest 3 resistances (red R1-R3) and supports (green S1-S3) from swing highs/lows
  (grouped within half an ATR; touches shown). If you hold the stock on paper: entry, stop, R1/S1 distance and
  reward:risk, with a warning when resistance is closer than your stop.
- NIFTY live chart: while a paper trade is open, the nearest 5-min swing resistance and support are drawn and shown
  under the trade (points away), with a warning when price is right at it.
- ✓✗ button = every breakout above the previous 20 candles' high is marked: ✓ real-looking, ? doubtful, ✗ fake (closed
  back below within 3 candles). Checks: volume >= 1.5x, strong close (buyers >= 65%), clear close above, no RSI
  divergence, room to the next resistance (>= 1 ATR), follow-through. The last breakout's checklist is under the chart.
- Telegram / 🚀 Breakouts: if a stock the bot alerted falls back more than 1% below its breakout level the same day ->
  "POSSIBLE FAKE BREAKOUT" (once per stock).
Rules of thumb, not backtested yet.
- NIFTY web chart (all 4 timeframes): ▲ breakouts above / ▼ breakdowns below the last 20 candles, each marked
  ✓ / ? / ✗ fake (closed candles only, NIFTY FUT volume). The chart label shows the latest one; a 1m/5m fake pops a toast.
  ✓✗ button next to 📋 Modules turns markers off/on.
- 🌍 Indices: GIFT Nifty (near-month NSE IX future via Kite) with its gap vs NIFTY 50. Shows "not in your Kite data" if
  your Kite account has no NSE IX data.
- Any share: search box at the top of the Modules page (NIFTY 500 names suggested; any NSE/BSE symbol works) or
  /kc RELIANCE in Telegram -> Kite-style chart with all timeframes and periods (buttons: in Telegram / browser / on my PC).

### Breakout rules v2 (tested on 1 year of NIFTY), short good alert, simpler keyboard
- Breakout markers: ⏳ wait (first 3 candles) · ✓ confirmed (held 3 candles AND the 3rd closed above the breakout
  candle high) · ? weak · ✗ fake (closed back below within 3) · ✗ failed (fell 0.5 ATR back below later). At the
  breakout candle ~50% fail; confirmed ones fail 20-30%. Win rate is still ~50% either way: use as a filter, not a signal.
- Good alert is short (/set good_short false = old format): one line per side, "Run 15m 64%↑ +21 · S-11 R+11" per window,
  "Key S .. | R .." = nearest 5-min swing levels, "⚠️ CE: resistance only 16 pts away" when within good_near_pts (20).
- Keyboard: Web chart / Modules / Update on the left, Buy CE / Buy PE / Sell all on the right, Login / Today / Settings.
  /chart /live /view /trade /levels /backtest still work from the Menu.

### 🔁 Failed-breakout reversal paper book + right-hand keyboard
- frevpaper.py: 5-min breakout that held 3 candles then failed (dark-red ✗) -> within 15 min, 1-min price < EMA9 < EMA21,
  RSI < 45, MACD hist < 0, -DI > +DI with ADX > 20 (mirror for CE) -> paper buy the opposite ATM option (frev_lots 10),
  exit at the 5-min middle Bollinger band, stop beyond the failed high/low (+0.1 ATR) or 15:15. Max 3/day, no new
  setups after 14:45. Backtest 1 year: ~34 trades, 81-92% wins, ~+Rs 49k at 10 lots; worst trade ~-Rs 12.8k.
  Entry one minute earlier gave only +Rs 28k: sensitive, needs 2-3 months of paper. /frev (🔁) results, /frev on|off.
- Keyboard: top row icons 🔑 login · 📅 today · ⚙️ settings · 🔄 update · 🔁 paper results; then name (left) + icon
  (right) for Web chart 📊, Modules 📋, Buy CE 🟢, Buy PE 🔴, Sell all 💰 (both do the same).

### 📒 My day (one tap)
Keyboard 📒 (top icon row) or /day opens a page with the NIFTY chart (1m / 5m) of any day - ◀ ▶ or the date box - with
every paper trade marked (▲ buy with its number, ▼ sell with the net Rs), the day's total after charges, and a list
(time in -> out, contract, buy -> sell, net). Includes the Buy CE / Buy PE panel trades and the 🔁 failed-breakout book.
Files: daytrades.py, day.html (served at /d by the web chart).

### 🪤 Failed breakouts module + 🔒 private sharing
- Evening swing scan (NIFTY 500): 🟢 FAILED BREAKDOWNS = first close under the 20-day low in the last 10 sessions, today
  the first close back above it (✅ Daily uptrend / ⚠️ downtrend). 🔻 FAILED BREAKOUTS = first close over the 20-day high,
  today the first close back below it ("YOU HOLD" if it is in your swing paper book). Watchlist only - NOT backtested.
  Modules page tile 🪤 Failed breakouts (two tabs) and the module inbox (stock_swing.trap_rows / fbo_rows).
- 🔒 Share (viewers.py): /viewers -> ➕ Add person makes a one-time invite link (24 h); the person opens it and taps Start.
  "📤 Share privately" under a module message, or 🔒 Share on the Modules page -> pick a person / All. The bot sends the
  list with Telegram protect_content (no forward / copy / save), with a free TradingView chart link per share, then one chart PICTURE per share (up to 8, sharechart.py): daily candles,
  EMA 21/50, S/R lines and every breakout / breakdown marked ✓ ? wait ✗ fake ✗ failed (same rules as sr.js) + details.
  Viewers can't use any command, but can TYPE A SHARE NAME (RBLBANK, RBL bank, Tata Motors) and get that share's chart
  picture with S/R and ✓ ✗ fake ✗ failed marks (forward-protected, max 20 a day each, needs your Kite login). ✖ Remove in /viewers.

### 🏠 One app (Dashboard + live chart)
📊 Web chart (and Telegram's menu button "App" next to the message box) opens /app: bottom tabs Home · Chart · Modules ·
My day · Settings. 09:15-15:30 on weekdays it opens on the live chart (the same web chart, every feature); otherwise on
the Home dashboard (NIFTY, today's paper P&L, last good alert, a tile per module with unread counts). Buy CE · Buy PE ·
Sell are always at the bottom right (right thumb). Paper only.

### 🌙 Night lock (wife's OTP)
/nightlock → ➕ Add guardian → send the one-time link to your wife; she taps Start on HER phone. Then 🌙 Switch ON.
23:00-06:00 the bot and the app are locked (alerts still come). Request unlock → a 6-digit OTP goes only to her Telegram
(works once, 10 min; 3 wrong = blocked 1 h). After her OTP it stays unlocked until morning; next night it locks again.
Change times: /nightlock times 23:00 06:00. Only the guardian can switch it off (/nightlock off from her phone).

### 📲 369Krishna phone app
/phoneapp → copy the link → open it in Chrome on the phone (Tailscale ON) → tap 📲 Install (or ⋮ → Install app).
The 369Krishna icon goes on the home screen and opens the app full screen (chart in trade hours, Home otherwise).
Always live data; if the PC/Tailscale is off it says "not reachable". Files: static/ (icons, sw.js), /manifest.json.

### 🔢👆 App PIN + fingerprint, 🔑 Kite login, 🔄 Update in the app
⚙️ Settings in the app: Kite login (opens Zerodha sign-in), Update the bot, My day, App PIN (4 digits), Fingerprint lock
(installed app in Chrome; set the PIN first as backup). Locks when the app opens or after 5 min away. 5 wrong PINs = wait
5 min. Forgot the PIN: send /apppin off in the bot. Home also has 🔑 Kite login · 🔄 Update · 📒 My day buttons.
