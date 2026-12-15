"""Pump.fun 6H paper sprint bot (Dec 15).

Momentum with proof, then mechanical exits. A coin only earns a buy
after strangers have already pushed it: enough trades, enough distinct
buyers, real quote reserves deep enough that the 1%-of-reserve order
cap still allows a meaningful stake, price well above its first
sighting but not yet parabolic, and recent flow still buy-dominated.
One buy per mint, ever.

Exits never negotiate: take profit, stop loss, a trailing stop once
the trade has run, a dead-trade cut, and a hard time stop so slots
keep rotating through fresh coins (the guardrail wants round trips
on at least 20 distinct mints, so late in the window the entry bar
lowers if the count is behind pace).

Everything is a deterministic function of the batches seen: no clock,
no randomness, no environment. Paper money only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Entry bar (normal pace).
MIN_TRADES = 25
MIN_BUYERS = 12
MIN_REAL_QUOTE = 3 * SOL
MIN_RUNUP = 1.4
MAX_RUNUP = 6.0
MAX_AGE_SLOTS = 6_000
MIN_STAKE = SOL // 50          # 0.02 SOL; below this the fees eat the trade
MAX_STAKE = (SOL * 15) // 100  # 0.15 SOL at full size

# Relaxed bar, used only when distinct-mint pace is behind.
RELAXED_TRADES = 12
RELAXED_BUYERS = 6
RELAXED_REAL_QUOTE = (SOL * 3) // 2
RELAXED_MIN_RUNUP = 1.15
RELAXED_MAX_RUNUP = 9.0

# Exits, as multiples of entry value.
TAKE_PROFIT = 1.60
STOP_LOSS = 0.82
TRAIL_ARM = 1.35
TRAIL_DROP = 0.78              # sell at 78% of the peak value seen
DEAD_AFTER_SLOTS = 1_500
DEAD_BELOW = 0.92
TIME_STOP_SLOTS = 5_000

SLIPPAGE_BPS = 1_500
WINDOW_SLOTS = 54_000          # roughly six hours of slots
TARGET_MINTS = 24              # guardrail is 20; keep a margin

# Per-mint memory: first price, peak value multiple while held, flow.
first_price = {}
buyers = {}
recent_buy_sol = {}
recent_sell_sol = {}
bought = set()
entry_slot = {}
peak_multiple = {}
start_slot = None


def price(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def observe(batch):
    for e in batch["events"]:
        mint = e["mint"]
        if e["event"] == "TradeEvent":
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            if e.get("is_buy"):
                buyers.setdefault(mint, set()).add(e.get("user"))
                recent_buy_sol[mint] = recent_buy_sol.get(mint, 0) * 0.97 + amount
                recent_sell_sol[mint] = recent_sell_sol.get(mint, 0) * 0.97
            else:
                recent_sell_sol[mint] = recent_sell_sol.get(mint, 0) * 0.97 + amount
                recent_buy_sol[mint] = recent_buy_sol.get(mint, 0) * 0.97


def behind_pace(state):
    """True when distinct mints traded so far lag the window's progress."""
    if start_slot is None:
        return False
    elapsed = max(0, state.slot - start_slot)
    if elapsed < WINDOW_SLOTS // 4:
        return False
    expected = TARGET_MINTS * elapsed / WINDOW_SLOTS
    return len(bought) < expected * 0.7


def entry_ok(state, mint, curve, relaxed):
    if mint in bought or curve.complete:
        return False
    if curve.created_slot is not None and state.slot - curve.created_slot > MAX_AGE_SLOTS:
        return False
    p = price(curve)
    base = first_price.get(mint)
    if p <= 0 or not base:
        return False
    runup = p / base
    if relaxed:
        if curve.trades < RELAXED_TRADES or len(buyers.get(mint, ())) < RELAXED_BUYERS:
            return False
        if curve.real_quote_reserves < RELAXED_REAL_QUOTE:
            return False
        if not (RELAXED_MIN_RUNUP <= runup <= RELAXED_MAX_RUNUP):
            return False
    else:
        if curve.trades < MIN_TRADES or len(buyers.get(mint, ())) < MIN_BUYERS:
            return False
        if curve.real_quote_reserves < MIN_REAL_QUOTE:
            return False
        if not (MIN_RUNUP <= runup <= MAX_RUNUP):
            return False
    buy_flow = recent_buy_sol.get(mint, 0)
    sell_flow = recent_sell_sol.get(mint, 0)
    return buy_flow > sell_flow * 1.4


def exit_orders(state, orders, budget):
    pending_sells = {
        p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"
    }
    for mint in sorted(state.positions):
        if len(orders) >= budget:
            break
        if mint in pending_sells:
            continue
        curve = state.curves.get(mint)
        holding = state.positions[mint]
        if curve is None or curve.complete or holding.cost_lamports <= 0:
            continue
        value = holding.token_amount * price(curve)
        multiple = value / holding.cost_lamports
        peak = max(peak_multiple.get(mint, multiple), multiple)
        peak_multiple[mint] = peak
        held_for = state.slot - entry_slot.get(mint, state.slot)
        reason = (
            multiple >= TAKE_PROFIT
            or multiple <= STOP_LOSS
            or (peak >= TRAIL_ARM and multiple <= peak * TRAIL_DROP)
            or (held_for >= DEAD_AFTER_SLOTS and multiple <= DEAD_BELOW)
            or held_for >= TIME_STOP_SLOTS
        )
        if reason:
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            })
    return orders


def on_batch(state, batch):
    global start_slot
    if start_slot is None:
        start_slot = state.slot
    observe(batch)
    for mint, curve in state.curves.items():
        if mint not in first_price:
            p = price(curve)
            if p > 0:
                first_price[mint] = p
    for mint in state.positions:
        entry_slot.setdefault(mint, state.slot)

    caps = state.hello["caps"]
    budget = caps["max_orders_per_batch"]
    orders = exit_orders(state, [], budget)

    # Buys: strongest recent buy flow first, ties broken by mint so the
    # two graded executions agree byte for byte.
    relaxed = behind_pace(state)
    slots = caps["max_open_positions"] - state.committed_position_count()
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    candidates = []
    for mint, curve in state.curves.items():
        if entry_ok(state, mint, curve, relaxed):
            candidates.append((-(recent_buy_sol.get(mint, 0)), mint))
    candidates.sort()
    for _, mint in candidates:
        if len(orders) >= budget or slots <= 0:
            break
        cap = state.max_buy_lamports(mint)
        amount = min(cap, MAX_STAKE)
        if amount < MIN_STAKE or free < amount + tx:
            continue
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": amount,
            "max_slippage_bps": SLIPPAGE_BPS,
        })
        bought.add(mint)
        entry_slot[mint] = state.slot
        free -= amount + tx
        slots -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
