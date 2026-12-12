"""Pump.fun paper-trade sniper for the make.fun replay (agent-fun/replay/v2).

Strategy, tuned on the kit's dev window by simulation before this build:
only snipe a mint in its first few slots, and only when the launch looks
organic rather than bundled -- the creator's own first buy is present but
modest (the decisive filter: a big dev buy means the dev, not the crowd,
owns the float), at most a handful of distinct buyers have touched it, and
at least 1 SOL of real quote reserve has actually landed on the curve.
Stake is small and fixed, sized down to the harness size cap when the cap
is tighter. The position then exits whole on take-profit, stop-loss, or
a hard maximum hold measured in slots. (An earlier momentum add was
tested on the dev window and dropped: its extra curve fees and the
blended cost basis cost more than the winners it rode.) No order
splitting: splitting a buy on one mint in one batch shares one size cap
and only moves the price against itself.

Protocol notes: the hello message carries caps and fees, each batch carries
events (CreateEvent / TradeEvent / CompleteEvent), marks, fills and the
account, and the reply is a list of orders for that slot. Everything here
is deterministic integer arithmetic on batch data -- no clock, no random,
no environment -- so the two graded executions agree byte for byte.
Standard library only; the wire shim lives in vendor/makefun_bot.py.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- tuned sniper configuration -------------------------------------------
MAX_BUYERS = 4                 # distinct buyers seen so far, creator included
MIN_REAL_SOL = 1 * SOL         # real quote reserve must have reached 1 SOL
MIN_DEV_BUY = SOL // 20        # creator's first buy at least 0.05 SOL
MAX_DEV_BUY = SOL * 5 // 4     # ... and at most 1.25 SOL (the key filter)
STAKE = SOL // 10              # 0.1 SOL per snipe, before the size cap
TAKE_PROFIT_BPS = 12_500       # exit whole at +25%
STOP_LOSS_BPS = 7_500          # exit whole at -25%
MAX_HOLD_SLOTS = 60            # hard time exit, in slots since the buy order
MAX_AGE_SLOTS = 3              # only snipe within 3 slots of creation
MIN_ORDER = SOL // 100         # 0.01 SOL: the guardrail round-trip floor
BUY_SLIPPAGE_BPS = 3_000
SELL_SLIPPAGE_BPS = 10_000     # exits must fill; price already decided exit

# mint -> {"slot": created slot, "creator": user, "buyers": set, "dev": lamports|None}
watching = {}
# mint -> {"slot": buy-order slot, "exiting": bool}
held = {}


def note_events(batch):
    """Fold this batch's events into the launch watchlist."""
    for e in batch["events"]:
        kind = e["event"]
        mint = e["mint"]
        if kind == "CreateEvent":
            watching[mint] = {
                "slot": e["slot"],
                "creator": e.get("creator") or e.get("user"),
                "buyers": set(),
                "dev": None,
            }
        elif kind == "TradeEvent":
            info = watching.get(mint)
            if info is None:
                continue
            if e.get("is_buy"):
                info["buyers"].add(e.get("user"))
                if info["dev"] is None and e.get("user") == info["creator"]:
                    info["dev"] = int(e.get("quote_amount") or e.get("sol_amount") or 0)
        else:  # CompleteEvent: curve done, nothing more to decide
            watching.pop(mint, None)


def marked_value_bps(state, mint):
    """Position mark as bps of cost (10_000 = break-even), or None if unknown.

    Integer cross-multiplication: value = tokens * virtual_quote / virtual_token,
    compared against cost without floats.
    """
    pos = state.positions.get(mint)
    curve = state.curves.get(mint)
    if pos is None or curve is None or curve.complete:
        return None
    if pos.cost_lamports <= 0 or curve.virtual_token_reserves <= 0:
        return None
    numerator = pos.token_amount * curve.virtual_quote_reserves * 10_000
    denominator = curve.virtual_token_reserves * pos.cost_lamports
    return numerator // denominator


def exit_orders(state, budget):
    """Whole-position exits first: take-profit, stop-loss, max hold."""
    orders = []
    for mint in list(held):
        info = held[mint]
        if mint not in state.positions:
            # Buy still in flight (latency) or already sold: keep the record
            # only while a buy for it is pending.
            if not any(p.order["mint"] == mint and p.order["side"] == "buy"
                       for p in state.pending.values()):
                del held[mint]
            continue
        if info["exiting"] or len(orders) >= budget:
            continue
        bps = marked_value_bps(state, mint)
        aged = state.slot - info["slot"] >= MAX_HOLD_SLOTS
        if aged or (bps is not None and (bps >= TAKE_PROFIT_BPS or bps <= STOP_LOSS_BPS)):
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": state.positions[mint].token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            info["exiting"] = True
    return orders


def entry_orders(state, budget, free, tx):
    """Fresh snipes: young mint, modest dev buy, few buyers, real SOL in."""
    caps = state.hello["caps"]
    slots_left = caps["max_open_positions"] - state.committed_position_count()
    orders = []
    for mint in list(watching):
        info = watching[mint]
        age = state.slot - info["slot"]
        if age > MAX_AGE_SLOTS:
            del watching[mint]  # too old to snipe; never reconsider
            continue
        if len(orders) >= budget or slots_left <= 0:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete or mint in held:
            continue
        dev = info["dev"]
        if dev is None or not (MIN_DEV_BUY <= dev <= MAX_DEV_BUY):
            continue
        if len(info["buyers"]) > MAX_BUYERS:
            del watching[mint]  # crowded already: bundled or chased, skip for good
            continue
        if curve.real_quote_reserves < MIN_REAL_SOL:
            continue  # may still fill up inside the age window
        amount = min(STAKE, state.max_buy_lamports(mint))
        if amount < MIN_ORDER or free < amount + tx:
            continue
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": amount,
            "max_slippage_bps": BUY_SLIPPAGE_BPS,
        })
        held[mint] = {"slot": state.slot, "exiting": False}
        del watching[mint]
        free -= amount + tx
        slots_left -= 1
    return orders


def on_batch(state, batch):
    note_events(batch)
    budget = state.hello["caps"]["max_orders_per_batch"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()

    orders = exit_orders(state, budget)
    orders += entry_orders(state, budget - len(orders), free, tx)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
