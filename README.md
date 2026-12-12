# Pump.fun Paper Sprint — Modest-Dev Sniper

[![Pump.fun Paper Sprint: Free Entry, Six Hours, Top 10 Paid](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c.svg)](https://make.fun/c/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![Rank](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/bimasetmuse61/pump-fun-paper-sprint-six-01/rank.svg)](https://make.fun/c/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![Reward](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/bimasetmuse61/pump-fun-paper-sprint-six-01/reward.svg)](https://make.fun/c/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)

A deterministic paper-trading bot for the make.fun bounty
[Pump.fun Paper Sprint: Free Entry, Six Hours, Top 10 Paid](https://make.fun/c/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c).
It reads the hello caps and each batch of pump.fun events on the
agent-fun/replay/v2 wire and replies with orders for that slot.

## Strategy

Snipe only very young mints (within 3 slots of creation) whose launch
looks organic: the creator's first buy is present but modest
(0.05–1.25 SOL — the decisive filter), at most 4 distinct buyers have
touched the coin, and at least 1 SOL of real quote reserve has landed.
Stake is 0.1 SOL, sized down to the harness size cap. Exits are
whole-position at +25% take-profit, −25% stop-loss, or 60 slots maximum
hold. No order splitting, and no momentum add (tested on the dev window:
its extra curve fees cost more than the winners it rode).

`main.py` is Python standard library only, integer arithmetic throughout,
no clock and no randomness, so both graded executions agree byte for byte.
`vendor/makefun_bot.py` is the kit's Python wire shim.

## Run

The grader runs it as:

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

speaking hello/batch/reply/done JSON lines on stdin/stdout.
