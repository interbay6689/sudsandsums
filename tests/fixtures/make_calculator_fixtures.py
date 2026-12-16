"""Write tests/fixtures/calculator_cases.json: random quotes with expected results from the
Python reference model. The JS engine is tested against this file."""
from __future__ import annotations

import json
import random
from pathlib import Path

from engine.pricing import Line, Quote, Setup, price_quote, price_range
from engine.spec import TRADES, load_engine_params, load_trade

SEED = 20261216
PER_TRADE = 100
OUT = Path(__file__).parent / "calculator_cases.json"


def main():
    rng = random.Random(SEED)
    rp = load_engine_params()["pricing"]
    cases = []
    for trade in TRADES:
        t = load_trade(trade)
        rates = {j.id: j.rate for j in t.job_types}
        for i in range(PER_TRADE):
            s = Setup(rng.choice([18, 20, 22.5]), rng.choice([0.1, 0.15]), rng.choice([0.6, 0.725]),
                      rng.choice([500, 800, 1250]), rng.choice([0, 80, 120]), rng.choice([0.25, 0.35]),
                      rng.choice([99, 150]), rng.choice([15, 25]))
            lines = []
            for _ in range(rng.randint(1, 4)):
                j = rng.choice(t.job_types).id
                mods = {m.id: rng.choice(m.options).id for m in t.modifiers if j in m.applies_to and rng.random() < .8}
                lines.append(Line(j, round(rng.choice([0, rng.uniform(1, 6000)]) if rng.random() < .1
                                           else rng.uniform(1, 6000), 2), mods))
            q = Quote(tuple(lines), rng.randint(1, 5), rng.choice([0, 15, 45]), rng.choice([0, 7.5, 30]),
                      tuple(a.id for a in t.addons if rng.random() < .3))
            r = price_quote(t, s, q, rates, rp["round_to"])
            rg = price_range(t, s, q, rates, rp["range_pct"], rp["round_to"])
            cases.append({
                "trade": trade, "id": f"{trade}_{i:03d}",
                "setup": {"wage": s.wage, "burden": s.burden, "vehiclePerMile": s.vehicle_per_mile,
                          "overheadMonthly": s.overhead_monthly, "billableHoursMonthly": s.billable_hours_monthly,
                          "targetMargin": s.target_margin, "jobMinimum": s.job_minimum,
                          "minProfitPerHour": s.min_profit_per_hour},
                "quote": {"lines": [{"jobType": l.job_type, "units": l.units, "modifiers": l.modifiers}
                                    for l in q.lines],
                          "crewSize": q.crew_size, "travelMinutes": q.travel_minutes,
                          "travelMiles": q.travel_miles, "addons": list(q.addons)},
                "expected": None if r is None else {
                    "personHours": r.person_hours, "onsiteHours": r.onsite_hours, "paidHours": r.paid_hours,
                    "cost": r.cost, "price": r.price, "walkAway": r.walk_away,
                    "profitPerHour": r.profit_per_hour, "range": list(rg)},
            })
    OUT.write_text(json.dumps(cases, indent=1))
    print(f"{len(cases)} cases -> {OUT}")


if __name__ == "__main__":
    main()
