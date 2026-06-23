"""Behavioural tests: the simulator and routers must obey the economics they claim."""
import numpy as np
import pytest

from slorouter import frontier, models, workload
from slorouter import router as R
from slorouter.simulator import simulate


@pytest.fixture(scope="module")
def trace():
    return workload.generate(2000, seed=1)


def test_pricing_and_latency_monotone():
    """Bigger model => not cheaper, and slower per output token."""
    opus, haiku = models.get("opus"), models.get("haiku")
    assert opus.cost_usd(1000, 1000) > haiku.cost_usd(1000, 1000)
    assert opus.latency_median_ms(500) > haiku.latency_median_ms(500)


def test_quality_monotone_in_capability_and_hardness():
    opus, qwen = models.get("opus"), models.get("qwen7b")
    # stronger model wins at every hardness
    for h in (0.1, 0.5, 0.9):
        assert opus.quality_prob(h) > qwen.quality_prob(h)
    # every model degrades as hardness rises
    assert qwen.quality_prob(0.2) > qwen.quality_prob(0.8)


def test_static_baselines_ordering(trace):
    opus = simulate(R.StaticRouter("opus"), trace).summary
    haiku = simulate(R.StaticRouter("haiku"), trace).summary
    # opus: higher quality, higher cost than haiku
    assert opus["quality"] > haiku["quality"]
    assert opus["cost_per_task"] > haiku["cost_per_task"]


def test_knob_dominates_a_static_baseline(trace):
    """The whole point: some lambda setting matches all-haiku quality for less money."""
    haiku = simulate(R.StaticRouter("haiku"), trace).summary
    beat = False
    for lam in np.geomspace(1, 1e4, 12):
        s = simulate(R.LambdaRouter(lam=float(lam), mu=0.3), trace).summary
        if s["quality"] >= haiku["quality"] and s["cost_per_task"] < haiku["cost_per_task"]:
            beat = True
            break
    assert beat, "no knob setting matched haiku quality at lower cost"


def test_lambda_monotone_cost(trace):
    """Higher lambda (more cost-averse) never costs more on average."""
    cheap = simulate(R.LambdaRouter(lam=1e5, mu=0.3), trace).summary
    rich = simulate(R.LambdaRouter(lam=1.0, mu=0.3), trace).summary
    assert cheap["cost_per_task"] <= rich["cost_per_task"]
    assert cheap["quality"] <= rich["quality"] + 1e-9


def test_latency_enforcement_lifts_slo(trace):
    """enforce_latency must not reduce SLO attainment vs. ignoring the budget."""
    on = simulate(R.LambdaRouter(lam=5.0, mu=0.0, enforce_latency=True), trace).summary
    off = simulate(R.LambdaRouter(lam=5.0, mu=0.0, enforce_latency=False), trace).summary
    assert on["slo_attainment"] >= off["slo_attainment"] - 1e-9


def test_cascade_escalates(trace):
    s = simulate(R.CascadeRouter(), trace).summary
    assert s["avg_calls"] > 1.0  # at least some requests escalate


def test_pareto_front_is_nonempty_and_nondominated(trace):
    out = frontier.sweep(trace)
    front = out["front"]
    assert len(front) >= 1
    for p in front:
        assert not any(frontier.is_dominated(p, q) for q in out["points"] if q is not p)


def test_determinism(trace):
    a = simulate(R.LambdaRouter(lam=100.0), trace, seed=3).summary
    b = simulate(R.LambdaRouter(lam=100.0), trace, seed=3).summary
    assert a == b
