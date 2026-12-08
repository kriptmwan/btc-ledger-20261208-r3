# STRATEGY.md — Broad Rally Rider (BTC Ledger r3)

## The market, as the bot sees it

The bot trades ETH, SOL and RAY quoted in BTC on 15-minute candles, starting
from 1 BTC of paper money. Every trade pays a 0.3% fee and fills at the next
candle's open. The score is final BTC × (1 − worst drawdown).

## The core observation

On the practice window the three assets spend roughly 216 of 288 steps going
nowhere (each within ~2% of flat) and then rally 7–10% together in the last
~50 steps. A bot that trades the chop pays fees to lose money; a bot that
waits for a broad rally and holds it keeps almost all of the move. Every rule
below exists to tell those two regimes apart.

## Entry — all of these must hold

1. **Trend:** EMA(12) above EMA(48) with the close above EMA(24) (before 48
   candles exist, EMA(12) above EMA(24) instead).
2. **Momentum + breakout:** the close is up more than 0.8% over the last 8
   candles and makes a new 24-candle high.
3. **Chop filter:** Wilder ADX(14) ≥ 20; before ADX is warm, the 24-candle
   range must be wider than 1.5%.
4. **Breadth:** at least one *other* asset must be rising at the same time
   (close above its EMA(24), 8-candle momentum above 0.8%). A lone asset
   spiking in chop is the classic whipsaw; a rally all three assets share is
   the real thing. Exception: an extreme lone move (8-candle momentum above
   3%) may enter on its own.
5. **Timing:** no new entries in the last 12 steps, at most three positions,
   no new buys past 6% equity drawdown, at least 24 candles of history.

## Size

45% of total holdings per entry, +10 points on a very strong move (momentum
above 1.5% and ADX ≥ 25), capped at 60%, and sized down to whatever free BTC
the account actually holds so a third position can still enter smaller
instead of being rejected outright.

## Exit — slow on purpose

- Sell everything when EMA(12) crosses back below EMA(48), or
- when the close falls 3.5% below the highest close since entry (trailing
  stop).

A close below EMA(24) alone does **not** exit: in a real rally that is
usually a pullback, and selling it pays fees to miss the rest of the move.

## Drawdown guard

If equity falls more than 3% below its peak, the bot sells the weakest
position immediately and halves new buy sizes until equity is back within
1.5% of the peak. The guard protects against a tail event, not normal noise.

## Bookkeeping

The bot keeps its own ledger in exact integer pBTC, mirroring the replay
rules: a buy spends floor(E × pct / 100) and fills at the next candle's open
less the 0.3% fee; a sell of N% sells that much of total holdings at the
latest close (or the whole position) with proceeds landing at the next open
less the fee. Fills are recognised when the asset's next line arrives exactly
one step later; a later line means the order was rejected and nothing
changed. Deterministic: no randomness, no network, no clock.

## Local results (kit practice window, 1–4 Dec 2026)

| | score | final BTC | worst DD | trades |
|---|---|---|---|---|
| r2 "Ledger Anchor" (incumbent) | 1.038659 | 1.059459 | 1.963% | 3 |
| **r3 "Broad Rally Rider"** | **1.055676** | **1.076904** | **1.971%** | **2** |

Verified with the kit's own `grade-local` (two executions, L1 regrade
reproduced byte for byte, 0 of 864 decisions rejected). The r3 edge over r2
comes from the breadth filter: it makes zero trades in the 216-step chop
(H1 score 1.0000) and deploys 45% into each of the two first rallying assets
at steps 230–231, holding both to the end. Neighbourhood check: 36 nearby
parameter sets all score 1.044–1.056 locally, so the result is a plateau,
not a tuned peak. The final window is unseen future data; nothing here is
fitted to it.
