"""Replay engine.

Push a trace through a router, charge realized cost and latency for every call,
and roll the delivered answer's quality from the *final* model in the chain using
the request's true hardness (the router may have optimized against a noised view).

Everything the dashboard plots comes out of `simulate`: mean $/task, delivered
quality (acceptance rate), the latency distribution and its P95, and the fraction
of requests that actually met their per-request latency SLO.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .router import Router
from .workload import Request


@dataclass
class Result:
    policy: str
    cost: np.ndarray            # $ per request
    latency: np.ndarray         # ms per request (felt, summed over cascade tiers)
    quality: np.ndarray         # 1.0 if delivered answer acceptable else 0.0
    n_calls: np.ndarray         # model invocations per request
    met_latency: np.ndarray     # bool: realized latency <= budget
    summary: dict = field(default_factory=dict)

    def compute_summary(self) -> "Result":
        self.summary = {
            "policy": self.policy,
            "cost_per_task": float(self.cost.mean()),
            "cost_total": float(self.cost.sum()),
            "quality": float(self.quality.mean()),
            "latency_p50": float(np.percentile(self.latency, 50)),
            "latency_p95": float(np.percentile(self.latency, 95)),
            "latency_p99": float(np.percentile(self.latency, 99)),
            "slo_attainment": float(self.met_latency.mean()),
            "avg_calls": float(self.n_calls.mean()),
        }
        return self


def simulate(router: Router, trace: list[Request], seed: int = 0) -> Result:
    rng = np.random.default_rng(seed)
    n = len(trace)
    cost = np.empty(n)
    latency = np.empty(n)
    quality = np.empty(n)
    n_calls = np.empty(n, dtype=int)
    met = np.empty(n, dtype=bool)

    for i, req in enumerate(trace):
        dec = router.decide(req, rng)
        c = 0.0
        lat = 0.0
        for m in dec.calls:
            c += m.cost_usd(req.tokens_in, req.tokens_out)
            lat += m.latency_sample_ms(req.tokens_out, rng)
        cost[i] = c
        latency[i] = lat
        quality[i] = 1.0 if dec.delivered_ok else 0.0
        n_calls[i] = len(dec.calls)
        met[i] = lat <= req.latency_budget_ms

    return Result(router.name, cost, latency, quality, n_calls, met).compute_summary()
