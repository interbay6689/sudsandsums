"""Reference pricing model. Every build target (XLSX, JS) is tested against this module."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .spec import Trade


@dataclass(frozen=True)
class Setup:
    wage: float                    # w: hourly wage per crew member
    burden: float                  # b: payroll burden as a fraction (0.15 = 15%)
    vehicle_per_mile: float        # v
    overhead_monthly: float
    billable_hours_monthly: float
    target_margin: float           # g: 0.35 = 35%
    job_minimum: float             # P_min
    min_profit_per_hour: float     # pi_min (Pro walk-away price)

    @property
    def overhead_per_hour(self) -> float:
        if self.billable_hours_monthly <= 0:
            return 0.0
        return self.overhead_monthly / self.billable_hours_monthly


@dataclass(frozen=True)
class Line:
    job_type: str
    units: float
    modifiers: dict = field(default_factory=dict)   # modifier id -> option id


@dataclass(frozen=True)
class Quote:
    lines: tuple[Line, ...]
    crew_size: int
    travel_minutes: float = 0.0
    travel_miles: float = 0.0
    addons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    person_hours: float     # H
    onsite_hours: float     # D
    paid_hours: float       # L
    cost: float             # C
    price: float            # P (rounded up)
    walk_away: float        # W
    profit_per_hour: float  # pi_h


def line_factor(trade: Trade, line: Line) -> float:
    f = 1.0
    for mod in trade.modifiers:
        if line.job_type in mod.applies_to and mod.id in line.modifiers:
            f *= mod.factor(line.modifiers[mod.id])
    return f


def round_up(x: float, step: float) -> float:
    # tolerate float noise so 125.0000000001 does not become 130
    return math.ceil(round(x / step, 9)) * step


def price_quote(trade: Trade, setup: Setup, quote: Quote, rates: dict[str, float],
                round_to: float = 5.0) -> Result | None:
    """rates: job type id -> units per person-hour (r0 in Core, r_q in Pro)."""
    active = [ln for ln in quote.lines if ln.units > 0]
    addons = [trade.addon(a) for a in quote.addons]
    if not active and not addons:
        return None
    if quote.crew_size < 1:
        raise ValueError("crew_size must be >= 1")

    n = quote.crew_size
    H = sum(ln.units * line_factor(trade, ln) / rates[ln.job_type] for ln in active)
    H += sum(a.minutes for a in addons) / 60.0
    setup_h = max((trade.job(ln.job_type).setup_minutes for ln in active), default=0.0) / 60.0
    D = H / n + setup_h
    travel_h = quote.travel_minutes / 60.0
    time_h = D + travel_h
    L = n * time_h

    materials = sum(ln.units * trade.job(ln.job_type).material_cost_per_unit for ln in active)
    materials += sum(a.cost for a in addons)
    C = (L * setup.wage * (1 + setup.burden) + materials
         + quote.travel_miles * setup.vehicle_per_mile + time_h * setup.overhead_per_hour)

    P = round_up(max(setup.job_minimum, C / (1 - setup.target_margin)), round_to)
    W = C + setup.min_profit_per_hour * time_h
    pi_h = (P - C) / time_h if time_h > 0 else 0.0
    return Result(H, D, L, C, P, W, pi_h)


def price_range(trade: Trade, setup: Setup, quote: Quote, rates: dict[str, float],
                range_pct: float, round_to: float = 5.0) -> tuple[float, float] | None:
    """Free-calculator range: faster rate gives the low end, slower rate the high end."""
    fast = {k: v * (1 + range_pct) for k, v in rates.items()}
    slow = {k: v * (1 - range_pct) for k, v in rates.items()}
    lo = price_quote(trade, setup, quote, fast, round_to)
    hi = price_quote(trade, setup, quote, slow, round_to)
    if lo is None or hi is None:
        return None
    return lo.price, hi.price
