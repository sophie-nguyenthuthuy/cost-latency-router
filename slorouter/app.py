"""Live dashboard server.

    uvicorn slorouter.app:app --port 8080
    # then open http://localhost:8080  (knobs as query params)
    #   /?price=0.03&noise=0.1   -> re-sweep at a new outcome price / difficulty noise

GET /api/sim?policy=lambda&lam=300  returns the raw metrics for one policy as JSON,
so the router is callable as a service, not just a chart.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from . import frontier, report
from . import router as R
from . import workload
from .simulator import simulate

app = FastAPI(title="slorouter")
DATA = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def _trace():
    p = DATA / "workload.jsonl"
    return workload.load(p) if p.exists() else workload.generate(6000)


@lru_cache(maxsize=16)
def _sweep(noise: float):
    return frontier.sweep(_trace(), difficulty_noise=noise)


@app.get("/", response_class=HTMLResponse)
def dashboard(price: float = 0.02, noise: float = 0.0):
    return report.build(_sweep(noise), price_per_outcome=price)


@app.get("/api/sim")
def api_sim(policy: str = "lambda", lam: float = 300.0, mu: float = 0.3,
            q_floor: float = 0.8, model: str = "haiku"):
    routers = {
        "lambda": R.LambdaRouter(lam=lam, mu=mu),
        "constrained": R.ConstrainedRouter(q_floor=q_floor),
        "cascade": R.CascadeRouter(),
        "static": R.StaticRouter(model),
    }
    rt = routers.get(policy)
    if rt is None:
        return JSONResponse({"error": f"unknown policy {policy}"}, status_code=400)
    return simulate(rt, _trace()).summary


@app.get("/api/frontier")
def api_frontier(noise: float = 0.0):
    out = _sweep(noise)
    return {"front": out["front"], "n_points": len(out["points"])}
