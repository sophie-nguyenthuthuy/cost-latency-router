"""Workload = a replayable trace of requests.

A request is the unit the router sees. Each carries a task type, realized input/
output token counts, and a latent `hardness` in [0,1] that drives the quality
model. The simulator replays whatever trace you hand it, so the bundled generator
is just a convenience: drop in `data/your_trace.jsonl` with the same fields and
you are running on real traffic.

The default mix below is a plausible production *agent* profile -- lots of cheap
classify/extract/route turns, a long tail of genuinely hard multi-step reasoning.
That skew is exactly why routing pays off: most turns do not need the frontier.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Request:
    id: int
    task: str
    tokens_in: int
    tokens_out: int
    hardness: float          # latent difficulty in [0,1]
    latency_budget_ms: float  # per-request SLO (varies by task)


# task -> (share, in_tok mean, out_tok mean, hardness mean, hardness sd, latency budget ms)
TASK_PROFILE = {
    "classify":   dict(share=0.30, t_in=600,  t_out=20,   h=0.20, hsd=0.10, budget=1500),
    "extract":    dict(share=0.22, t_in=1200, t_out=120,  h=0.30, hsd=0.12, budget=2500),
    "route":      dict(share=0.13, t_in=400,  t_out=15,   h=0.18, hsd=0.08, budget=1200),
    "summarize":  dict(share=0.15, t_in=2500, t_out=300,  h=0.45, hsd=0.15, budget=6000),
    "code":       dict(share=0.12, t_in=1500, t_out=600,  h=0.68, hsd=0.16, budget=12000),
    "reason":     dict(share=0.08, t_in=1800, t_out=800,  h=0.86, hsd=0.12, budget=20000),
}


def _draw_int(rng, mean, rel_sd=0.5, lo=1):
    """Lognormal-ish positive integer around `mean`."""
    val = rng.lognormal(np.log(max(mean, 1)), rel_sd)
    return int(max(lo, round(val)))


def generate(n: int = 5000, seed: int = 7) -> list[Request]:
    rng = np.random.default_rng(seed)
    tasks = list(TASK_PROFILE)
    shares = np.array([TASK_PROFILE[t]["share"] for t in tasks])
    shares = shares / shares.sum()
    out: list[Request] = []
    for i in range(n):
        t = tasks[rng.choice(len(tasks), p=shares)]
        p = TASK_PROFILE[t]
        h = float(np.clip(rng.normal(p["h"], p["hsd"]), 0.02, 0.99))
        out.append(Request(
            id=i,
            task=t,
            tokens_in=_draw_int(rng, p["t_in"], 0.45),
            tokens_out=_draw_int(rng, p["t_out"], 0.6),
            hardness=h,
            latency_budget_ms=float(p["budget"]),
        ))
    return out


def save(reqs: list[Request], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for r in reqs:
            f.write(json.dumps(asdict(r)) + "\n")


def load(path: str | Path) -> list[Request]:
    out = []
    with Path(path).open() as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(Request(**json.loads(line)))
    return out
