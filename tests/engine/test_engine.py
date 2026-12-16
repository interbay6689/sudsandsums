import math

import pytest
from hypothesis import given, settings, strategies as st

from engine.calibration import LogRow, calibrate, row_rate
from engine.pricing import Line, Quote, Setup, price_quote, price_range
from engine.spec import TRADES, SpecError, load_engine_params, load_trade

P = load_engine_params()
SETUP = Setup(wage=22, burden=0.15, vehicle_per_mile=0.70, overhead_monthly=900,
              billable_hours_monthly=120, target_margin=0.35, job_minimum=150, min_profit_per_hour=25)


def base_rates(t):
    return {j.id: j.rate for j in t.job_types}


# ---------- spec ----------

@pytest.mark.parametrize("trade", TRADES)
def test_specs_load_in_test_mode(trade):
    t = load_trade(trade)
    assert t.job_types and all(j.rate > 0 for j in t.job_types)


@pytest.mark.parametrize("trade", TRADES)
def test_release_build_blocked_while_rates_unreviewed(trade):
    with pytest.raises(SpecError, match="release build blocked"):
        load_trade(trade, "release")


# ---------- pricing ----------

def test_known_value_pressure_washing():
    t = load_trade("pressure_washing")
    q = Quote((Line("flat_concrete", 700),), crew_size=1, travel_minutes=30, travel_miles=10)
    r = price_quote(t, SETUP, q, base_rates(t))
    # H = 700/700 = 1; D = 1 + 20/60; time = D + 0.5
    time_h = 1 + 20 / 60 + 0.5
    cost = time_h * 22 * 1.15 + 700 * 0.02 + 10 * 0.70 + time_h * 900 / 120
    assert r.cost == pytest.approx(cost)
    assert r.price == 150  # cost/(1-0.35) is below the minimum
    assert r.walk_away == pytest.approx(cost + 25 * time_h)


def test_empty_quote_is_none():
    t = load_trade("pressure_washing")
    assert price_quote(t, SETUP, Quote((Line("flat_concrete", 0),), 1), base_rates(t)) is None


def test_modifier_not_applicable_is_ignored():
    t = load_trade("pressure_washing")
    plain = price_quote(t, SETUP, Quote((Line("flat_concrete", 2000),), 1), base_rates(t))
    storied = price_quote(t, SETUP, Quote((Line("flat_concrete", 2000, {"stories": "three"}),), 1), base_rates(t))
    assert plain.cost == pytest.approx(storied.cost)


trade_st = st.sampled_from(TRADES)


@st.composite
def quotes(draw):
    t = load_trade(draw(trade_st))
    jobs = draw(st.lists(st.sampled_from([j.id for j in t.job_types]), min_size=1, max_size=4))
    lines = []
    for jid in jobs:
        mods = {}
        for m in t.modifiers:
            if jid in m.applies_to:
                mods[m.id] = draw(st.sampled_from([o.id for o in m.options]))
        lines.append(Line(jid, draw(st.floats(1, 6000)), mods))
    q = Quote(tuple(lines), draw(st.integers(1, 5)), draw(st.floats(0, 120)), draw(st.floats(0, 80)),
              tuple(draw(st.lists(st.sampled_from([a.id for a in t.addons]), max_size=2, unique=True))))
    return t, q


@settings(max_examples=300, deadline=None)
@given(quotes())
def test_pricing_properties(tq):
    t, q = tq
    r = price_quote(t, SETUP, q, base_rates(t))
    assert r.price >= SETUP.job_minimum
    assert r.price % 5 == 0
    assert r.price >= r.cost / (1 - SETUP.target_margin) - 1e-6
    assert r.walk_away >= r.cost
    lo, hi = price_range(t, SETUP, q, base_rates(t), P["pricing"]["range_pct"])
    assert lo <= r.price <= hi


@settings(max_examples=200, deadline=None)
@given(quotes(), st.floats(1.01, 3))
def test_price_monotone_in_units(tq, scale):
    t, q = tq
    bigger = Quote(tuple(Line(l.job_type, l.units * scale, l.modifiers) for l in q.lines),
                   q.crew_size, q.travel_minutes, q.travel_miles, q.addons)
    assert price_quote(t, SETUP, bigger, base_rates(t)).cost > price_quote(t, SETUP, q, base_rates(t)).cost


# ---------- calibration ----------

def pw():
    return load_trade("pressure_washing")


def row(units=1400, crew=1, onsite=140, src="live", **kw):
    return LogRow("flat_concrete", units, crew, onsite, source=src, **kw)


def test_no_data_returns_base_rate():
    c = calibrate(pw(), [], "flat_concrete", 1, 700, P)
    assert c.rate_quote == 700 and c.label == "Base rate" and c.delta == 0


def test_row_rate_normalizes_setup_and_crew():
    # 1400 sqft, crew 2, 80 min onsite, 20 setup -> 1 h productive -> 700 per person-hour
    assert row_rate(pw(), row(units=1400, crew=2, onsite=80)) == pytest.approx(700)


def test_ten_past_jobs_reach_calibrated():
    rows = [row(onsite=140, src="past") for _ in range(10)]  # (140-20)/60 = 2h -> 700
    c = calibrate(pw(), rows, "flat_concrete", 1, 700, P)
    assert c.n_eff == 5 and c.label == "Calibrated"


def test_blend_weights_follow_k():
    rows = [row(onsite=20 + 120 * 700 / 500) for _ in range(5)]  # personal rate 500
    c = calibrate(pw(), rows, "flat_concrete", 1, 700, P)
    assert c.median == pytest.approx(500)
    assert c.rate_blend == pytest.approx((5 * 500 + 5 * 700) / 10)
    # identical rows: MAD floors at 5% of the median
    assert c.delta == pytest.approx(0.84 * 1.4826 * 0.05 / 5 ** 0.5)


def test_outlier_removed():
    rows = [row(onsite=140)] * 4 + [row(onsite=145), row(onsite=135), row(onsite=600)]
    c = calibrate(pw(), rows, "flat_concrete", 1, 700, P)
    assert c.n == 7 and c.n_eff == 6


def test_window_keeps_last_30():
    old = [row(onsite=20 + 120 * 700 / 300)] * 30
    new = [row(onsite=140)] * 30
    c = calibrate(pw(), old + new, "flat_concrete", 1, 700, P)
    assert c.median == pytest.approx(700) and c.n == 30


def test_segment_falls_back_to_pooled():
    rows = [row(crew=2, onsite=80)] * 6 + [row(crew=1, onsite=140)]
    c = calibrate(pw(), rows, "flat_concrete", 1, 700, P)
    assert c.scope == "pooled" and c.n == 7


@settings(max_examples=300, deadline=None)
@given(st.lists(st.tuples(st.floats(200, 5000), st.integers(1, 4), st.floats(25, 900),
                          st.sampled_from(["live", "past"])), max_size=40))
def test_calibration_properties(data):
    rows = [LogRow("flat_concrete", u, c, o, source=s) for u, c, o, s in data]
    cal = calibrate(pw(), rows, "flat_concrete", 1, 700, P)
    assert 0 <= cal.delta <= P["calibration"]["delta_max"]
    assert cal.rate_quote > 0
    assert cal.rate_quote <= cal.rate_blend + 1e-9
    assert not math.isnan(cal.rate_quote)
    if cal.n_eff < P["calibration"]["min_neff_margin"]:
        assert cal.delta == 0
