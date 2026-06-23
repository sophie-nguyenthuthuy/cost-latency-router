"""Routing policies.

A router maps a Request to a `Decision`: the ordered list of models actually
invoked. For everything except the cascade that list has one element. The cascade
may invoke several tiers in sequence, so its decision carries the full chain --
the simulator charges cost and latency for *every* call in it.

The router predicts hardness and output length before dispatch. `difficulty_noise`
models an imperfect difficulty estimator: set it >0 and the router optimizes
against a noisy view of hardness, which is what degrades naive threshold routing
in the real world.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import models
from .models import Model
from .workload import Request


@dataclass(frozen=True)
class Decision:
    calls: list[Model]          # models invoked, in order; last one delivers
    delivered_ok: bool          # was the delivered answer acceptable (realized)


def _roll_ok(model: Model, hardness: float, rng: np.random.Generator) -> bool:
    return bool(rng.random() < model.quality_prob(hardness))


class Router:
    name: str = "router"

    def decide(self, req: Request, rng: np.random.Generator) -> Decision:  # noqa: ARG002
        raise NotImplementedError

    # routers that need a predicted hardness use this (optionally noised)
    def _pred_hardness(self, req: Request, rng: np.random.Generator,
                       noise: float) -> float:
        if noise <= 0:
            return req.hardness
        return float(np.clip(req.hardness + rng.normal(0, noise), 0.0, 1.0))


class StaticRouter(Router):
    """Always one model. The all-opus / all-haiku baselines live here."""

    def __init__(self, model_name: str):
        self.model = models.get(model_name)
        self.name = f"static:{model_name}"

    def decide(self, req: Request, rng: np.random.Generator) -> Decision:
        return Decision([self.model], _roll_ok(self.model, req.hardness, rng))


class CascadeRouter(Router):
    """Cheap -> expensive, with a noisy verifier deciding accept vs. escalate.

    At each tier the model produces an acceptable answer with its quality_prob;
    a verifier of accuracy `verifier_acc` reads that and either accepts (stop) or
    escalates. Every attempted tier costs money and adds latency -- this is the
    policy that trades tail latency for cheap average cost.
    """

    def __init__(self, tiers: list[str] | None = None, verifier_acc: float = 0.85):
        self.tiers = [models.get(t) for t in (tiers or ["qwen7b", "haiku", "sonnet", "opus"])]
        self.verifier_acc = verifier_acc
        self.name = "cascade"

    def decide(self, req: Request, rng: np.random.Generator) -> Decision:
        chain: list[Model] = []
        delivered_ok = False
        for i, m in enumerate(self.tiers):
            chain.append(m)
            ok = _roll_ok(m, req.hardness, rng)
            delivered_ok = ok
            if i == len(self.tiers) - 1:
                break
            verifier_says_ok = ok if rng.random() < self.verifier_acc else not ok
            if verifier_says_ok:
                break  # accept this tier's answer; its realized ok is delivered
        return Decision(chain, delivered_ok)


class LambdaRouter(Router):
    """The knob. Pick argmax_m [ quality - lam*cost - mu*(latency/budget) ].

    Sweeping `lam` from high (cost-averse -> cheap models) to low (quality-first
    -> frontier models) traces the cost/quality Pareto frontier. `mu` adds latency
    pressure; `enforce_latency` additionally *drops* any model whose predicted
    median latency blows the per-request budget, so the SLO holds by construction.
    """

    def __init__(self, lam: float, mu: float = 0.0, enforce_latency: bool = True,
                 difficulty_noise: float = 0.0):
        self.lam = lam
        self.mu = mu
        self.enforce_latency = enforce_latency
        self.difficulty_noise = difficulty_noise
        self.name = f"lambda:{lam:.4g}"

    def decide(self, req: Request, rng: np.random.Generator) -> Decision:
        h = self._pred_hardness(req, rng, self.difficulty_noise)
        best, best_val = None, -math.inf
        feasible = []
        for m in models.all_models():
            lat = m.latency_median_ms(req.tokens_out)
            if self.enforce_latency and lat > req.latency_budget_ms:
                continue
            feasible.append(m)
            cost = m.cost_usd(req.tokens_in, req.tokens_out)
            val = m.quality_prob(h) - self.lam * cost - self.mu * (lat / req.latency_budget_ms)
            if val > best_val:
                best, best_val = m, val
        if best is None:  # nothing fits the latency budget -> fastest available
            best = min(models.all_models(),
                       key=lambda m: m.latency_median_ms(req.tokens_out))
        return Decision([best], _roll_ok(best, req.hardness, rng))


class ConstrainedRouter(Router):
    """Hard SLO form: minimize cost s.t. predicted quality >= q_floor AND
    predicted median latency <= budget. Falls back to the highest-quality model
    that still meets latency when the floor is infeasible.

    This is the policy you ship when the contract states a quality floor: the knob
    is `q_floor` itself, and sweeping it traces the same frontier from the
    constraint side.
    """

    def __init__(self, q_floor: float, difficulty_noise: float = 0.0):
        self.q_floor = q_floor
        self.difficulty_noise = difficulty_noise
        self.name = f"constrained:q>={q_floor:.2f}"

    def decide(self, req: Request, rng: np.random.Generator) -> Decision:
        h = self._pred_hardness(req, rng, self.difficulty_noise)
        lat_ok = [m for m in models.all_models()
                  if m.latency_median_ms(req.tokens_out) <= req.latency_budget_ms]
        pool = lat_ok or models.all_models()
        meets = [m for m in pool if m.quality_prob(h) >= self.q_floor]
        if meets:
            best = min(meets, key=lambda m: m.cost_usd(req.tokens_in, req.tokens_out))
        else:  # floor infeasible -> best quality we can afford on latency
            best = max(pool, key=lambda m: m.quality_prob(h))
        return Decision([best], _roll_ok(best, req.hardness, rng))
