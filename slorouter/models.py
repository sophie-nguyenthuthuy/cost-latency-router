"""Model registry: pricing, latency profile, and a latent-capability quality model.

Numbers here are *grounded but editable*. Prices are public list prices ($/1M
tokens) as of early 2026; self-hosted lines are amortized GPU cost estimates.
Latency profiles (ttft + time-per-output-token) are order-of-magnitude realistic.
Swap any of these for measured values from your own fleet — nothing downstream
assumes they are exact, only that they are consistent across models.

The quality model is deliberately *latent*: each model has a scalar capability
`cap`, each request a scalar `hardness`, and the probability of an acceptable
answer is a logistic in (cap - hardness). This reproduces the one fact that makes
routing worth doing: small models are near-parity on easy requests and fall off a
cliff on hard ones, while frontier models hold up. Replace `quality_prob` with a
lookup table of measured per-task win-rates and the rest of the stack is unchanged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    name: str
    provider: str
    # pricing, US$ per 1M tokens
    price_in: float
    price_out: float
    # latency profile (milliseconds)
    ttft_ms: float          # time to first token (fixed overhead)
    tpot_ms: float          # time per output token
    lat_sigma: float        # lognormal noise on total latency (tail width)
    # latent capability on a 0..1 scale (only relative ordering matters)
    cap: float

    def cost_usd(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.price_in + tokens_out * self.price_out) / 1e6

    def latency_median_ms(self, tokens_out: int) -> float:
        """Noise-free latency the router can *predict* before dispatching."""
        return self.ttft_ms + tokens_out * self.tpot_ms

    def latency_sample_ms(self, tokens_out: int, rng) -> float:
        """Realized latency with a lognormal tail (what the user actually feels)."""
        median = self.latency_median_ms(tokens_out)
        return median * math.exp(rng.normal(0.0, self.lat_sigma))

    def quality_prob(self, hardness: float, k: float = 6.0) -> float:
        """P(acceptable answer) = sigmoid(k * (cap - hardness))."""
        return 1.0 / (1.0 + math.exp(-k * (self.cap - hardness)))


# A realistic routing menu spanning the cost/quality frontier:
# three Claude tiers (premium -> cheap) plus two self-hosted open models.
REGISTRY: dict[str, Model] = {
    "opus": Model("opus", "anthropic", price_in=15.0, price_out=75.0,
                  ttft_ms=620, tpot_ms=18, lat_sigma=0.35, cap=0.95),
    "sonnet": Model("sonnet", "anthropic", price_in=3.0, price_out=15.0,
                    ttft_ms=450, tpot_ms=10, lat_sigma=0.32, cap=0.82),
    "haiku": Model("haiku", "anthropic", price_in=0.80, price_out=4.0,
                   ttft_ms=300, tpot_ms=5, lat_sigma=0.30, cap=0.62),
    "llama70b": Model("llama70b", "self-host", price_in=0.60, price_out=0.80,
                      ttft_ms=400, tpot_ms=12, lat_sigma=0.40, cap=0.66),
    "qwen7b": Model("qwen7b", "self-host", price_in=0.10, price_out=0.20,
                    ttft_ms=150, tpot_ms=4, lat_sigma=0.45, cap=0.46),
}

# default ordering cheap -> expensive (used by cascade)
BY_COST = sorted(REGISTRY.values(), key=lambda m: m.price_out)


def get(name: str) -> Model:
    return REGISTRY[name]


def all_models() -> list[Model]:
    return list(REGISTRY.values())
