"""slorouter -- cost/latency/quality-aware agent router with an explicit Pareto frontier."""
from . import frontier, models, router, simulator, workload

__all__ = ["models", "workload", "router", "simulator", "frontier"]
__version__ = "0.1.0"
