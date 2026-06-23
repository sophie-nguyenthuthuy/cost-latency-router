# Design — Cost/Latency-Aware Agent Router

## Problem

A production agent fields a heavy-tailed stream of requests: most are easy
(classify, route, extract), a minority are genuinely hard (multi-step reasoning,
code). Serving everything with the frontier model is correct but expensive and
slow; serving everything with a small model is cheap but fails the hard tail.
We want a **policy** that picks model/path per request to minimise cost subject to
**service-level objectives**: a per-request latency budget, a quality floor, and a
$/task ceiling. And we want to *see* the trade-off, not assert it — hence an
explicit Pareto frontier.

## Model (the four primitives)

For model `m` and request with input/output tokens `(tᵢ, tₒ)` and latent hardness
`h ∈ [0,1]`:

1. **Cost** — `C(m) = (tᵢ·pᵢ + tₒ·pₒ)/1e6`, linear in tokens at list/amortized price.
2. **Latency** — predictable median `L(m) = ttft_m + tₒ·tpot_m`; realized latency
   `= L(m)·exp(𝒩(0, σ_m))`, a lognormal tail. The router optimises against the
   median; the simulator charges the realized draw, so P95 emerges from the tail.
3. **Quality** — `q(m,h) = σ(k·(cap_m − h))`. A latent capability per model and a
   latent hardness per request, through a logistic. This is the one structural
   fact that makes routing pay: small models are at parity on easy requests and
   fall off a cliff on hard ones. *Swap this for measured per-task win-rates and
   the rest is unchanged.*
4. **Delivered outcome** — Bernoulli(`q`). "Quality" reported = acceptance rate.

## Policies

- **Static(m)** — baseline; pins one model. all-opus / all-haiku bracket the menu.
- **Cascade** — cheap→expensive with a noisy verifier (`verifier_acc`) deciding
  accept-vs-escalate at each tier. Every attempted tier costs money and *adds*
  latency. Trades tail latency for cheap average cost; good quality, bad P95.
- **Lambda(λ, μ)** — **the knob**. Per request, pick
  `argmaxₘ [ q(m,h) − λ·C(m) − μ·(L(m)/budget) ]`, optionally dropping any model
  whose predicted median latency busts the budget (`enforce_latency`). Sweeping λ
  from small (quality-first) to large (cost-averse) traces the cost/quality
  frontier; μ adds latency pressure.
- **Constrained(q_floor)** — hard-SLO form: `min C(m)` s.t. `q(m,h) ≥ q_floor` and
  `L(m) ≤ budget`. The knob is the floor itself. This is what you ship when the
  contract states a quality floor.

`difficulty_noise` perturbs the hardness the router *sees* (not the true one),
modelling an imperfect difficulty estimator — the realistic failure mode of naive
threshold routers.

## Pareto frontier

Each policy evaluation yields a triple `(cost_per_task, quality, latency_p95)`.
Point *p* is dominated by *q* iff *q* is no worse on all three (≤ cost, ≤ P95,
≥ quality) and strictly better on one. The frontier is the non-dominated set; the
dashboard tags every point on/off it. Baselines are evaluated too so you can see
them sit on or inside the frontier (cascade is typically *inside* — dominated on
P95).

## Why a simulator, not live calls

Decoupling the policy from real inference lets us (a) sweep hundreds of operating
points in milliseconds, (b) get a stable P95 from a known latency model instead of
a noisy sample, and (c) run in CI with no keys/GPUs. The cost is fidelity of the
quality and latency models — which is exactly why every parameter lives in one
editable file and the loader accepts real traces. The router code is identical
whether the backend is the simulator or a real dispatch layer; `app.py:/api/sim`
already exposes it as a service.

## Validation

`tests/test_router.py` asserts the economics rather than golden numbers: pricing
and latency are monotone in model size; quality is monotone in capability and
(inversely) hardness; **some** λ matches all-haiku quality for strictly less money
(the core claim); higher λ never costs more; `enforce_latency` never lowers SLO
attainment; cascade escalates; the frontier is non-empty and non-dominated; runs
are deterministic under a fixed seed.

---

## ADR-001 — Knob as Lagrangian relaxation vs. per-request LP

**Status:** accepted · **Date:** 2026-06-23

**Context.** We need to map a multi-objective routing problem (cost, quality,
latency) to a tunable single objective the operator can dial against an SLO.

**Options.**
1. **Per-request constrained LP/ILP** — exact `min cost s.t. quality, latency`.
   Optimal per request, but heavier, and the operator-facing control is a vector
   of constraints, not one number.
2. **Lagrangian knob** (`q − λ·cost − μ·latency`) — relax the constraints into a
   weighted objective; sweep λ to trace the frontier.
3. **Learned classifier → model** — train a router on labelled difficulty.
   Best ceiling, but needs labels and retraining, and couples to a difficulty
   model we'd then have to monitor for drift.

**Decision.** Ship **(2)** as the primary knob and **(1)** (`ConstrainedRouter`)
as the hard-SLO form for contractual quality floors. The Lagrangian gives a single
operator dial that *is* the frontier-tracing parameter and maps cleanly to the
margin objective (`λ` ≈ shadow price of quality). Keep latency as a hard feasibility
filter rather than only a soft penalty, so the SLO holds by construction.

**Consequences.** One number to expose to operators and to pin in a contract.
(3) remains an upgrade path: a learned difficulty estimator simply feeds a better
`hardness` into the same knob — and `difficulty_noise` already quantifies how much
estimator error costs. The Lagrangian can miss the exact constraint corner that an
LP would hit; acceptable because we sweep λ densely and verify SLO attainment
post-hoc in the simulator.
