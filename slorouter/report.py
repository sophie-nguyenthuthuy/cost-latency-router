"""Build the cost / quality / latency dashboard as one self-contained HTML file.

Five panels:
  1. KPI strip + the headline (knob vs. best static baseline).
  2. Cost vs. quality frontier (the classic 2D view), colour = P95 latency.
  3. 3D cost x quality x P95 with Pareto points called out.
  4. Cost vs. P95 latency.
  5. Outcome-pricing panel: margin = price*quality - cost across the knob, with the
     margin-maximising operating point marked. This is the bridge to outcome-based
     pricing -- the routing knob is the same knob that maximises gross margin under
     a contractual quality floor.
"""
from __future__ import annotations

import plotly.graph_objects as go

DARK = "#0d1117"
PANEL = "#161b22"
FG = "#e6edf3"
ACCENT = "#58a6ff"
GOOD = "#3fb950"
WARN = "#d29922"
GRID = "#30363d"

_LAYOUT = dict(
    paper_bgcolor=PANEL, plot_bgcolor=PANEL, font=dict(color=FG, size=13),
    margin=dict(l=60, r=20, t=50, b=50),
)


def _baselines(points):
    return [p for p in points if p["kind"] in ("baseline", "cascade")]


def _knob(points):
    return sorted([p for p in points if p["kind"] == "lambda"], key=lambda p: p["cost_per_task"])


def _fig_cost_quality(points):
    fig = go.Figure()
    knob = _knob(points)
    fig.add_trace(go.Scatter(
        x=[p["cost_per_task"] * 1000 for p in knob],
        y=[p["quality"] for p in knob],
        mode="lines+markers", name="λ knob (router)",
        line=dict(color=ACCENT, width=2),
        marker=dict(size=9, color=[p["latency_p95"] / 1000 for p in knob],
                    colorscale="Turbo", showscale=True,
                    colorbar=dict(title="P95 (s)", x=1.01, len=0.75, y=0.45)),
        text=[f"λ={p.get('lam',0):.0f}<br>SLO={p['slo_attainment']*100:.0f}%" for p in knob],
        hovertemplate="$%{x:.3f}/1k · q=%{y:.3f}<br>%{text}<extra></extra>",
    ))
    for p in _baselines(points):
        is_casc = p["kind"] == "cascade"
        fig.add_trace(go.Scatter(
            x=[p["cost_per_task"] * 1000], y=[p["quality"]],
            mode="markers+text", name="cascade" if is_casc else "static model",
            legendgroup="casc" if is_casc else "static",
            showlegend=is_casc or p["policy"] == "static:opus",
            marker=dict(size=13, symbol="diamond",
                        color=GOOD if is_casc else WARN, line=dict(color=FG, width=1)),
            text=[p["policy"].replace("static:", "")], textposition="top center",
            textfont=dict(size=11),
            hovertemplate=f"{p['policy']}<br>$%{{x:.3f}}/1k · q=%{{y:.3f}}"
                          f"<br>P95={p['latency_p95']/1000:.1f}s<extra></extra>",
        ))
    fig.update_layout(title="Cost vs. quality — knob dominates the static menu",
                      xaxis_title="cost ($ / 1k tasks, log)", yaxis_title="delivered quality",
                      xaxis_type="log", showlegend=True,
                      legend=dict(bgcolor="rgba(13,17,23,0.85)", bordercolor=GRID,
                                  borderwidth=1, x=0.99, y=0.04, xanchor="right",
                                  yanchor="bottom", font=dict(size=11)),
                      **_LAYOUT)
    fig.update_xaxes(gridcolor=GRID); fig.update_yaxes(gridcolor=GRID)
    return fig


def _fig_3d(points):
    fig = go.Figure()
    front = [p for p in points if p.get("pareto")]
    dom = [p for p in points if not p.get("pareto")]
    for grp, color, name, size in [(dom, GRID, "dominated", 4),
                                   (front, ACCENT, "Pareto-optimal", 7)]:
        fig.add_trace(go.Scatter3d(
            x=[p["cost_per_task"] * 1000 for p in grp],
            y=[p["latency_p95"] / 1000 for p in grp],
            z=[p["quality"] for p in grp],
            mode="markers", name=name,
            marker=dict(size=size, color=color, opacity=0.9),
            text=[p["policy"] for p in grp],
            hovertemplate="%{text}<br>$%{x:.3f}/1k · P95=%{y:.1f}s · q=%{z:.3f}<extra></extra>",
        ))
    fig.update_layout(
        title="Pareto frontier — cost × P95 latency × quality",
        scene=dict(
            xaxis=dict(title="$/1k", backgroundcolor=PANEL, gridcolor=GRID, color=FG),
            yaxis=dict(title="P95 (s)", backgroundcolor=PANEL, gridcolor=GRID, color=FG),
            zaxis=dict(title="quality", backgroundcolor=PANEL, gridcolor=GRID, color=FG),
        ),
        legend=dict(bgcolor=PANEL, bordercolor=GRID, borderwidth=1), **_LAYOUT)
    return fig


def _fig_cost_latency(points):
    fig = go.Figure()
    knob = _knob(points)
    fig.add_trace(go.Scatter(
        x=[p["latency_p95"] / 1000 for p in knob],
        y=[p["cost_per_task"] * 1000 for p in knob],
        mode="lines+markers", name="λ knob",
        line=dict(color=ACCENT, width=2), marker=dict(size=8, color=ACCENT)))
    for p in _baselines(points):
        fig.add_trace(go.Scatter(
            x=[p["latency_p95"] / 1000], y=[p["cost_per_task"] * 1000],
            mode="markers+text", name=p["policy"],
            marker=dict(size=12, symbol="diamond",
                        color=GOOD if p["kind"] == "cascade" else WARN),
            text=[p["policy"].replace("static:", "")], textposition="top center",
            textfont=dict(size=10), showlegend=False))
    fig.update_layout(title="Cost vs. P95 latency", xaxis_title="P95 latency (s)",
                      yaxis_title="cost ($ / 1k, log)", yaxis_type="log",
                      showlegend=False, **_LAYOUT)
    fig.update_xaxes(gridcolor=GRID); fig.update_yaxes(gridcolor=GRID)
    return fig


def _fig_pricing(points, price_per_outcome, q_floor=0.75):
    """margin = price*quality - cost, swept along the knob."""
    knob = _knob(points)
    xs = [p["cost_per_task"] * 1000 for p in knob]
    margin = [(price_per_outcome * p["quality"] - p["cost_per_task"]) * 1000 for p in knob]
    feasible = [p["quality"] >= q_floor for p in knob]
    best_i = max(range(len(knob)),
                 key=lambda i: margin[i] if feasible[i] else -1e9)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=list(range(len(knob))), y=margin,
        marker_color=[GOOD if (feasible[i] and i == best_i) else
                      (ACCENT if feasible[i] else GRID) for i in range(len(knob))],
        text=[f"q={p['quality']:.2f}" for p in knob], textposition="outside",
        textfont=dict(size=9),
        hovertemplate="op pt %{x}<br>margin $%{y:.2f}/1k<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=WARN, dash="dot"))
    fig.update_layout(
        title=f"Outcome pricing — margin @ ${price_per_outcome:.3f}/task "
              f"(floor q≥{q_floor}); ★ best feasible op pt",
        xaxis_title="operating point (cheap → premium along knob)",
        yaxis_title="gross margin ($ / 1k tasks)", showlegend=False, **_LAYOUT)
    fig.update_xaxes(gridcolor=GRID); fig.update_yaxes(gridcolor=GRID)
    return fig, knob[best_i], margin[best_i]


def _kpi_card(label, value, sub=""):
    return f"""<div class="kpi"><div class="kpi-val">{value}</div>
    <div class="kpi-lab">{label}</div><div class="kpi-sub">{sub}</div></div>"""


def build(sweep_out: dict, price_per_outcome: float = 0.02) -> str:
    points = sweep_out["points"]
    base = {p["policy"]: p for p in _baselines(points)}
    knob = _knob(points)
    # headline: cheapest knob point matching all-haiku quality
    haiku = base.get("static:haiku")
    opus = base.get("static:opus")
    match = min((p for p in knob if p["quality"] >= haiku["quality"]),
                key=lambda p: p["cost_per_task"], default=knob[0])
    save_vs_haiku = (1 - match["cost_per_task"] / haiku["cost_per_task"]) * 100

    f_cq = _fig_cost_quality(points)
    f_3d = _fig_3d(points)
    f_cl = _fig_cost_latency(points)
    f_pr, best_pt, best_margin = _fig_pricing(points, price_per_outcome)

    def emb(fig, first=False):
        return fig.to_html(full_html=False,
                           include_plotlyjs=("inline" if first else False),
                           config={"displayModeBar": False})

    kpis = "".join([
        _kpi_card("knob vs. all-haiku", f"−{save_vs_haiku:.0f}% cost",
                  f"same quality q≥{haiku['quality']:.2f}"),
        _kpi_card("all-opus floor", f"${opus['cost_per_task']*1000:.1f}/1k",
                  f"SLO {opus['slo_attainment']*100:.0f}% · P95 {opus['latency_p95']/1000:.0f}s"),
        _kpi_card("Pareto points", f"{len(sweep_out['front'])}",
                  f"of {len(points)} policies evaluated"),
        _kpi_card("best feasible margin", f"${best_margin:.1f}/1k",
                  f"@ ${price_per_outcome:.3f}/task · q={best_pt['quality']:.2f}"),
    ])

    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>SLO Router — cost / quality / latency</title>
<style>
  body{{background:{DARK};color:{FG};font-family:-apple-system,Segoe UI,Roboto,sans-serif;
       margin:0;padding:24px;}}
  h1{{font-size:22px;margin:0 0 2px}} .sub{{color:#8b949e;margin:0 0 18px;font-size:14px}}
  .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px}}
  .kpi{{background:{PANEL};border:1px solid {GRID};border-radius:10px;padding:14px 16px}}
  .kpi-val{{font-size:24px;font-weight:700;color:{ACCENT}}}
  .kpi-lab{{font-size:13px;margin-top:4px}} .kpi-sub{{font-size:11px;color:#8b949e;margin-top:2px}}
  .grid{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}
  .card{{background:{PANEL};border:1px solid {GRID};border-radius:10px;overflow:hidden}}
  .full{{grid-column:1/3}}
  .foot{{color:#8b949e;font-size:12px;margin-top:18px}}
</style></head><body>
<h1>Cost / Latency-Aware Agent Router</h1>
<p class="sub">One knob (λ) routes each request across a 5-model menu under SLO constraints —
traced as an explicit Pareto frontier, tied to outcome-based margin.</p>
<div class="kpis">{kpis}</div>
<div class="grid">
  <div class="card full">{emb(f_cq, first=True)}</div>
  <div class="card">{emb(f_3d)}</div>
  <div class="card">{emb(f_cl)}</div>
  <div class="card full">{emb(f_pr)}</div>
</div>
<p class="foot">Menu: opus · sonnet · haiku · llama70b · qwen7b. Trace replayed through the
replay simulator; latency P95 from a lognormal tail; quality from a latent
capability×hardness model. Prices = public list / amortized self-host — edit
<code>slorouter/models.py</code> to match your fleet.</p>
</body></html>"""
