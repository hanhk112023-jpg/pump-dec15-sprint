# Pump.fun 6H paper sprint bot (Dec 15)

[![make.fun bounty](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![entry rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/hanhk112023-jpg/pump-dec15-sprint/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![entry reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/hanhk112023-jpg/pump-dec15-sprint/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)

Paper trading only, on the pumpfun-replay harness. Momentum with
proof: a coin earns one buy only after at least 25 trades from at
least 12 distinct buyers, at least 3 SOL of real quote reserves, a
price 1.4x to 6x its first sighting, and recent flow still dominated
by buys. Stake is capped at 0.15 SOL and by the harness size cap.

Exits are mechanical: +60% take-profit, -18% stop-loss, a trailing
stop that arms at +35% and sells 22% below the peak, a dead-trade
cut, and a 5,000-slot time stop so the five position slots keep
rotating through fresh coins. If the distinct-mint count falls
behind the pace the 20-mint guardrail needs, the entry bar lowers
late in the window. Decisions are deterministic functions of the
batches seen. `vendor/` holds make.fun's Python SDK shim, copied
unchanged as its header directs.

Run it with `python3 main.py` inside the harness.

Built for a make.fun bounty.
