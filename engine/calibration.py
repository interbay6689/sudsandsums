"""Reference calibration engine (Pro). Mirrors the spec section "מנוע הכיול" step by step."""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

from .pricing import Line, line_factor
from .spec import Trade


@dataclass(frozen=True)
class LogRow:
    job_type: str
    units: float
    crew_size: int
    onsite_minutes: float
    modifiers: dict = field(default_factory=dict)
    setup_minutes: float | None = None     # None -> spec default for the job type
    source: str = "live"                   # "live" or "past"
    exclude: bool = False


@dataclass(frozen=True)
class Calibration:
    scope: str          # "segment" | "pooled"
    n: int              # rows in window
    n_eff: float
    median: float       # m (after outlier filter)
    mad: float          # MAD of the window (before filter)
    rate_blend: float   # r_b
    delta: float
    rate_quote: float   # r_q
    label: str          # "Base rate" | "Preliminary" | "Calibrated"


def crew_bucket(crew_size: int) -> int:
    return min(max(int(crew_size), 1), 3)


def row_rate(trade: Trade, row: LogRow) -> float | None:
    setup = trade.job(row.job_type).setup_minutes if row.setup_minutes is None else row.setup_minutes
    productive_h = (row.onsite_minutes - setup) / 60.0
    if row.units <= 0 or row.crew_size < 1 or productive_h <= 0:
        return None
    f = line_factor(trade, Line(row.job_type, row.units, row.modifiers))
    return row.units * f / (row.crew_size * productive_h)


def _window(trade: Trade, rows: list[LogRow], job_type: str, bucket: int | None, size: int):
    picked = []
    for row in rows:
        if row.exclude or row.job_type != job_type:
            continue
        if bucket is not None and crew_bucket(row.crew_size) != bucket:
            continue
        r = row_rate(trade, row)
        if r is None:
            continue
        picked.append((r, row))
    return picked[-size:]


def _stats(window, r0: float, p: dict, scope: str) -> Calibration:
    c = p["calibration"]
    rates = [r for r, _ in window]
    n = len(rates)
    if n == 0:
        return Calibration(scope, 0, 0.0, 0.0, 0.0, r0, 0.0, r0, "Base rate")
    med = statistics.median(rates)
    mad_raw = statistics.median(abs(r - med) for r in rates)
    mad = max(mad_raw, c["mad_floor_pct"] * med)
    if n < c["min_n_filter"]:
        kept = window
    else:
        limit = c["mad_k"] * c["mad_scale"] * mad
        kept = [(r, row) for r, row in window if abs(r - med) <= limit]
    m = statistics.median(r for r, _ in kept)
    n_eff = sum(1.0 if row.source == "live" else c["past_weight"] for _, row in kept)
    k = c["prior_strength_k"]
    rb = (n_eff * m + k * r0) / (n_eff + k)
    cv = c["mad_scale"] * mad / m if m else 0.0
    delta = 0.0 if n_eff < c["min_neff_margin"] else min(c["delta_max"], c["z"] * cv / math.sqrt(n_eff))
    rq = rb * (1 - delta)
    label = "Base rate" if n_eff == 0 else ("Preliminary" if n_eff < c["calibrated_neff"] else "Calibrated")
    return Calibration(scope, n, n_eff, m, mad, rb, delta, rq, label)


def calibrate(trade: Trade, rows: list[LogRow], job_type: str, crew_size: int,
              r0: float, params: dict) -> Calibration:
    c = params["calibration"]
    seg = _stats(_window(trade, rows, job_type, crew_bucket(crew_size), c["window"]), r0, params, "segment")
    if seg.n_eff >= c["segment_fallback_neff"]:
        return seg
    return _stats(_window(trade, rows, job_type, None, c["window"]), r0, params, "pooled")
