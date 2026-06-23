"""CLI:  python -m slorouter <gen|sim|frontier|report>"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import frontier, report, workload
from . import router as R
from .simulator import simulate

DATA = Path(__file__).resolve().parent.parent / "data"
TRACE = DATA / "workload.jsonl"


def _trace(n=5000):
    if TRACE.exists():
        return workload.load(TRACE)
    reqs = workload.generate(n)
    workload.save(reqs, TRACE)
    return reqs


def cmd_gen(args):
    reqs = workload.generate(args.n, args.seed)
    workload.save(reqs, TRACE)
    print(f"wrote {len(reqs)} requests -> {TRACE}")


def cmd_sim(args):
    trace = _trace()
    policies = {
        "all-opus": R.StaticRouter("opus"),
        "all-haiku": R.StaticRouter("haiku"),
        "cascade": R.CascadeRouter(),
        "lambda(SLO)": R.LambdaRouter(lam=300.0, mu=0.3, enforce_latency=True),
        "constrained(q>=.8)": R.ConstrainedRouter(q_floor=0.8),
    }
    rows = [simulate(p, trace).summary for p in policies.values()]
    for name, s in zip(policies, rows):
        print(f"{name:22s}  ${s['cost_per_task']*1000:7.3f}/1k  "
              f"q={s['quality']:.3f}  p95={s['latency_p95']/1000:6.2f}s  "
              f"SLO={s['slo_attainment']*100:5.1f}%  calls={s['avg_calls']:.2f}")


def cmd_frontier(args):
    trace = _trace()
    out = frontier.sweep(trace, difficulty_noise=args.noise)
    (DATA / "frontier.json").write_text(json.dumps(out, indent=2))
    print(f"{len(out['front'])} pareto-optimal points of {len(out['points'])} "
          f"-> {DATA/'frontier.json'}")


def cmd_report(args):
    trace = _trace()
    out = frontier.sweep(trace, difficulty_noise=args.noise)
    html = report.build(out, price_per_outcome=args.price)
    path = DATA / "dashboard.html"
    path.write_text(html)
    print(f"wrote dashboard -> {path}")


def main():
    ap = argparse.ArgumentParser("slorouter")
    sub = ap.add_subparsers(required=True)
    g = sub.add_parser("gen"); g.add_argument("-n", type=int, default=5000); g.add_argument("--seed", type=int, default=7); g.set_defaults(fn=cmd_gen)
    s = sub.add_parser("sim"); s.set_defaults(fn=cmd_sim)
    f = sub.add_parser("frontier"); f.add_argument("--noise", type=float, default=0.0); f.set_defaults(fn=cmd_frontier)
    r = sub.add_parser("report"); r.add_argument("--noise", type=float, default=0.0); r.add_argument("--price", type=float, default=0.02); r.set_defaults(fn=cmd_report)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
