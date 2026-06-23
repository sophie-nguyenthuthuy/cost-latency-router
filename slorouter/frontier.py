"""Pareto frontier: sweep the knob, keep the non-dominated operating points.

We evaluate a family of policies and report, for each, the triple
(cost_per_task, quality, latency_p95). A point is Pareto-optimal if no other point
is at least as good on all three objectives (cheaper, higher quality, faster) and
strictly better on one. Baselines (all-opus, all-haiku, cascade) are evaluated too
so you can *see* them sit on or inside the frontier.
"""
from __future__ import annotations

import numpy as np

from . import router as R
from .simulator import simulate
from .workload import Request


def is_dominated(p: dict, q: dict) -> bool:
    """Does q dominate p?  (lower cost, lower p95, higher quality)."""
    not_worse = (q["cost_per_task"] <= p["cost_per_task"]
                 and q["latency_p95"] <= p["latency_p95"]
                 and q["quality"] >= p["quality"])
    strictly_better = (q["cost_per_task"] < p["cost_per_task"]
                       or q["latency_p95"] < p["latency_p95"]
                       or q["quality"] > p["quality"])
    return not_worse and strictly_better


def pareto_front(points: list[dict]) -> list[dict]:
    front = []
    for p in points:
        if not any(is_dominated(p, q) for q in points if q is not p):
            front.append(p)
    return front


def sweep(trace: list[Request], seed: int = 0,
          difficulty_noise: float = 0.0) -> dict:
    """Evaluate baselines + a lambda sweep; tag each point on/off the frontier."""
    points: list[dict] = []

    # baselines: pin every single model + the cascade
    for name in ["opus", "sonnet", "haiku", "llama70b", "qwen7b"]:
        s = simulate(R.StaticRouter(name), trace, seed).summary
        s["kind"] = "baseline"
        points.append(s)
    s = simulate(R.CascadeRouter(), trace, seed).summary
    s["kind"] = "cascade"
    points.append(s)

    # the knob: lambda from quality-first (small lam) to cost-averse (large lam)
    for lam in np.geomspace(1.0, 1e5, 22):
        rt = R.LambdaRouter(lam=float(lam), mu=0.3, enforce_latency=True,
                            difficulty_noise=difficulty_noise)
        s = simulate(rt, trace, seed).summary
        s["kind"] = "lambda"
        s["lam"] = float(lam)
        points.append(s)

    front = pareto_front(points)
    front_ids = {id(p) for p in front}
    for p in points:
        p["pareto"] = id(p) in front_ids
    return {"points": points, "front": front}
