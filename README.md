# Cost / Latency-Aware Agent Router

One knob routes each request across a menu of models under SLO constraints
(P95 latency, $/task, quality floor), and exposes the achievable **Pareto
frontier** of cost × quality × latency — then ties the chosen operating point to
**outcome-based gross margin**.

This is the mechanism under "we charge per outcome": the routing knob is the same
knob that protects margin while honouring the SLO in the contract.

![dashboard](docs/dashboard.png)

## What's here

| Piece | File | What it does |
|-------|------|--------------|
| Model registry | `slorouter/models.py` | 5-model menu (opus·sonnet·haiku·llama70b·qwen7b); price, latency profile, latent-capability quality model |
| Workload | `slorouter/workload.py` | replayable request trace (grounded agent-traffic mix); generator + JSONL loader |
| Routers | `slorouter/router.py` | `Static`, `Cascade`, `Lambda` (the knob), `Constrained` (hard SLO) |
| Simulator | `slorouter/simulator.py` | replay a trace, charge realized cost+latency per call, roll delivered quality |
| Frontier | `slorouter/frontier.py` | sweep the knob + baselines, compute the non-dominated set |
| Dashboard | `slorouter/report.py` + `app.py` | self-contained HTML + live FastAPI server |

## Quickstart

```bash
pip install -e .                      # numpy, scipy, plotly, fastapi, uvicorn
python -m slorouter gen -n 6000       # write data/workload.jsonl
python -m slorouter sim               # compare policies in the terminal
python -m slorouter report            # build data/dashboard.html
uvicorn slorouter.app:app --port 8133 # live dashboard at http://localhost:8133
pytest -q                             # 9 behavioural tests
```

`make demo` does gen → sim → report in one shot.

## The headline

On the bundled 6k-request trace (`python -m slorouter sim`):

| policy | $/1k tasks | quality | P95 | SLO met | calls |
|--------|-----------:|--------:|----:|--------:|------:|
| all-opus | 39.7 | 0.916 | 21.7s | 62% | 1.00 |
| all-haiku | 2.12 | 0.755 | 6.0s | 99% | 1.00 |
| cascade | 7.99 | 0.894 | 20.1s | 86% | 1.64 |
| **λ-knob (cost-matched)** | **~1.4** | **0.755** | 8.0s | 98% | 1.00 |
| constrained (q≥0.8) | 10.8 | 0.812 | 13.3s | 92% | 1.00 |

The knob matches all-haiku's quality at **~35% less cost** by sending the easy
30%+ of traffic (classify/route) to a 7B model and reserving the frontier for the
hard tail — and it stays inside the latency SLO by construction. all-opus buys
+16pts of quality but blows the P95 budget on 38% of requests.

## Run it on *your* traffic

The simulator replays whatever trace you hand it. Drop a JSONL with fields
`{id, task, tokens_in, tokens_out, hardness, latency_budget_ms}` into `data/` and
point the loader at it. Replace the prices/latencies in `models.py` with measured
values from your fleet, or swap `Model.quality_prob` for a lookup of real
per-task win-rates — nothing downstream changes.

See `DESIGN.md` for the math and `PITCH.md` for the outcome-pricing framing.
