# The router *is* the pricing model

> FDE framing — why a cost/latency-aware router is the mechanism under
> outcome-based pricing, not a side project.

## The pitch in one line

When you sell **outcomes** ("$X per resolved ticket", "$Y per extracted invoice")
instead of tokens, your gross margin is `price·quality − cost_per_task`. The
routing knob is the single control that moves `cost_per_task` and `quality`
together along the Pareto frontier — so **tuning the router is tuning the margin**,
under a quality floor you can write into the contract.

## The three things a buyer actually asks

1. **"Will it be good enough?"** → a contractual **quality floor** (`q ≥ q₀`).
   The `ConstrainedRouter` enforces it per request; the simulator reports the
   realized acceptance rate on their own replayed traffic.
2. **"Will it be fast enough?"** → a **P95 latency SLO** per request class. The
   knob's `enforce_latency` filter guarantees the budget by construction; the
   dashboard shows attainment % per operating point.
3. **"What does it cost *you*?"** → the **$/task** at the chosen operating point,
   and therefore the margin at the agreed price. The dashboard's pricing panel
   marks the **margin-maximising feasible operating point** directly.

Every one of these is a number on the dashboard, computed on the customer's trace.
That is the FDE deliverable: not "trust us", but "here is your frontier, here is
the point we'd run you at, here is the margin it implies."

## Why this beats the two obvious alternatives

- **All-frontier-model pricing** is honest but uncompetitive: on the demo trace
  all-opus is **19× the cost** of the cost-matched knob point and **misses the
  latency SLO on 38% of requests**. You cannot price outcomes profitably from
  there.
- **All-cheap-model pricing** wins on cost but caps quality below most floors
  (q≈0.75) and has no headroom for the hard tail — the first hard request class
  blows the quality SLA.

The knob is the only option that lets you **quote a floor and a price and still
keep margin**, because it spends the expensive model only where it changes the
outcome.

## Demoable artifacts

- **Live dashboard** (`uvicorn slorouter.app:app`): cost×quality×latency frontier,
  SLO attainment, and the margin curve with the ★ operating point — re-sweeps on
  `?price=` and `?noise=`.
- **Router-as-a-service** (`/api/sim`, `/api/frontier`): the same policy that draws
  the chart, callable as JSON — the path to production is "swap the simulator
  backend for real dispatch", not a rewrite.
- **The frontier on the customer's own trace**: drop their logs in as JSONL, re-run
  `report`, and the entire pricing conversation is grounded in their traffic.

## What I'd say in the room

> "Outcome pricing only works if you can prove the floor and protect the margin.
> This router is the proof and the protection in one object: pick your floor, I'll
> show you the cheapest point on the frontier that holds it on your traffic, and
> that point *is* your unit economics. The knob you tune to win the deal is the
> same knob your ops team tunes to keep the deal profitable."
