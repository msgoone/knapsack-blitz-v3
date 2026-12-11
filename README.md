# Knapsack Blitz V3 — Lagrangian core fixing, bound-pruned frontier, SWAR DP, MITM

[![make.fun](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313.svg)](https://make.fun/c/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=badge&utm_medium=readme)
[![rank](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/msgoone/knapsack-blitz-v3/rank.svg)](https://make.fun/c/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/leaderboard?utm_source=badge&utm_medium=readme)
[![reward](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/msgoone/knapsack-blitz-v3/reward.svg)](https://make.fun/c/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/leaderboard?utm_source=badge&utm_medium=readme)

Exact 0/1 knapsack solver in one Python file (`main.py`, standard library
only). It reads the single batch file in `/input` and writes one answer per
case to `/output`.

## Method, per case

1. **Fast exit** — if every item fits, answer is the total value (slice sums,
   no per-item loop). Unusable (`w > W`) and zero-value items are dropped in
   one comprehension. For large `n` with small `W`, only the best `W // w`
   values per weight survive (more can never fit).
2. **Small cases** (`n <= 14`) — Pareto frontier of nondominated
   `(weight, value)` states, merged with built-in sort.
3. **Lagrangian core fixing** — greedy by value density gives a lower bound;
   the break item's ratio is lambda. The exact integer Lagrangian upper bound
   `lambda*W + sum(max(0, v - lambda*w))` and the gap fix items in or out
   whenever their reduced cost exceeds the gap. If the gap is below 1, the
   greedy bound is already optimal (this closes the small-value shapes
   outright). A stubborn core (> 28 items) triggers one hardening round:
   alternative greedies, 1-1 swap local search, and lambda retuned over
   ratios near the break item, then re-extraction.
4. **Bound-pruned frontier** over the remaining core (typically 1-26 items),
   pruning states whose Lagrangian bound cannot beat the incumbent, with a
   work budget that falls back instead of exploding.
5. **Fallbacks** — meet-in-the-middle with packed 35-bit value lanes for a
   large correlated core, SWAR packed DP over capacities (one bigint, biased
   subtraction lane-max), or SWAR DP over values (min weight per value),
   chosen by estimated packed size. Heavy imports (`bisect`, `operator`) are
   lazy, inside the fallback that needs them.

## Local measurements (this VM, Python 3.12, min of repeated runs)

Public practice test (20 cases, N=80-120, W=500-800): **2.9 ms** excluding
parse, answers exact. Simulated hidden shapes, parse included:

| shape | min ms |
|---|---|
| 1,500 small cases | 34 |
| 3 x 15,000 all-fit (~1 MB) | 34 |
| N=20,000, W=4,000, 250 usable | 6.5 |
| 40 mixed cases | 4.2 |
| MITM N=26/28/30 (one correlated) | 102 |
| N=150, W=8,000, v = w + 800 | 1.0 |
| N=20,000, W=60 | 17 |
| practice-like 20 | 3.3 |
| 2 x N=500, values 1-4 | 0.8 |

Correctness: 600 randomized cases across five styles (uniform, correlated,
tiny values, huge weights/values, repeated weights) checked against brute
force for the full solver and each engine (frontier, SWAR capacity, SWAR
value, MITM) — zero mismatches; all 4 public examples exact. The correlated
N=30 meet-in-the-middle shape is the known bottleneck (~90 ms of the total);
frontier methods explode there, so it goes straight to MITM.
