# Broad Rally Rider — BTC Ledger r3

[![BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kriptmwan/btc-ledger-20261208-r3/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/kriptmwan/btc-ledger-20261208-r3/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the [BTC Ledger](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
competition on make.fun: it trades ETH, SOL and RAY against BTC on 15-minute
candles, starting from 1 BTC of paper money, and is scored on final BTC ×
(1 − worst drawdown).

**The idea:** sit out the chop, deploy big when the whole market moves
together, and ride the move to the end. Entries need an EMA trend, an
8-candle momentum + Donchian breakout, an ADX chop filter, and — the key
rule — **breadth**: at least one other asset rising at the same time. Exits
are slow by design (EMA cross or a 3.5% trailing stop), and a 3% equity
drawdown guard dumps the weakest position. See [STRATEGY.md](STRATEGY.md)
for the full rules.

**Local results** (kit practice window, verified with `grade-local`, two
executions, byte-for-byte reproducible):

| | score | final BTC | worst drawdown | trades |
|---|---|---|---|---|
| r2 "Ledger Anchor" | 1.038659 | 1.059459 | 1.963% | 3 |
| **r3 "Broad Rally Rider"** | **1.055676** | **1.076904** | **1.971%** | **2** |

Run it: `python3 main.py` — it reads one JSON candle per line on stdin and
writes one JSON decision (`hold`, `buy`/`sell` with `pct`) per line on
stdout. Standard library only, deterministic, no network.
