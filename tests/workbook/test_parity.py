"""Layer 3: every output cell of the generated workbook vs the Python reference model.
All case files are recalculated in a single LibreOffice run."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import openpyxl
import pytest

from engine.calibration import LogRow, calibrate, crew_bucket
from engine.pricing import Line, Quote, Setup, price_quote
from engine.spec import load_engine_params, load_trade
from workbook.build import DEFAULT_SETUP, build

from engine.spec import TRADES
PARAMS = load_engine_params()
SEED = 20261216
N_CASES = {"core_quick": 70, "core_model": 70, "pro": 70}   # per trade


def setup_from(values: dict) -> Setup:
    return Setup(values["Wage"], values["Burden"], values["VehiclePerMile"], values["OverheadMonthly"],
                 values["BillableHours"], values["TargetMargin"], values["JobMinimum"], values["MinProfitHour"])


def rand_setup(rng):
    return {"Wage": rng.choice([18, 20, 22.5, 25]), "Burden": rng.choice([0.1, 0.15, 0.2]),
            "VehiclePerMile": rng.choice([0.6, 0.7, 0.725]), "MilesPerTravelMinute": rng.choice([0.4, 0.5, 0.6]),
            "OverheadMonthly": rng.choice([500, 800, 1250]), "BillableHours": rng.choice([80, 120, 160]),
            "TargetMargin": rng.choice([0.25, 0.35, 0.45]), "JobMinimum": rng.choice([99, 150, 200]),
            "MinProfitHour": rng.choice([15, 25, 40])}


def rand_mods(rng, t, job):
    return {m.id: rng.choice(m.options).id for m in t.modifiers if job in m.applies_to and rng.random() < 0.8}


def rand_log(rng, t, n):
    rows = []
    for _ in range(n):
        j = rng.choice(t.job_types)
        units = rng.choice([0, rng.uniform(100, 4000)]) if rng.random() < 0.05 else rng.uniform(100, 4000)
        onsite = rng.uniform(10, 600)
        rows.append(LogRow(j.id, round(units, 1), rng.choice([1, 1, 2, 3, 4]), round(onsite, 1),
                           rand_mods(rng, t, j.id),
                           setup_minutes=rng.choice([None, None, round(rng.uniform(0, 40), 1)]),
                           source=rng.choice(["live", "live", "past"]),
                           exclude=rng.random() < 0.05))
    # a block of identical rows in some logs exercises the MAD floor
    if n and rng.random() < 0.3:
        rows += [rows[0]] * rng.randint(3, 8)
    return rows


def make_cases():
    rng = random.Random(SEED)
    cases = []
    for trade in TRADES:
        cases += _cases_for(rng, trade)
    return cases


def _cases_for(rng, trade):
    t = load_trade(trade)
    cases = []
    for kind, count in N_CASES.items():
        for i in range(count):
            c = {"trade": trade, "kind": kind, "id": f"{trade}_{kind}_{i:03d}", "setup": rand_setup(rng), "my_rate": {}}
            if rng.random() < 0.3:
                j = rng.choice(t.job_types)
                c["my_rate"][j.id] = round(j.rate * rng.uniform(0.6, 1.4), 1)
            if kind == "core_quick" or kind == "pro":
                j = rng.choice(t.job_types).id
                quick_mods = {k: v for k, v in rand_mods(rng, t, j).items() if k in t.quote_fields}
                c["quick"] = {"job": j, "units": round(rng.uniform(0, 5000), 1) if rng.random() > 0.05 else 0,
                              "mods": quick_mods, "crew": rng.randint(1, 4),
                              "travel_min": rng.choice([0, 15, 40, 75])}
            if kind == "core_model" or kind == "pro":
                lines = []
                for _ in range(rng.randint(1, 5)):
                    j = rng.choice(t.job_types).id
                    lines.append({"job": j, "units": round(rng.uniform(50, 4000), 1), "mods": rand_mods(rng, t, j)})
                c["model"] = {"lines": lines, "crew": rng.randint(1, 4), "travel_min": rng.choice([0, 20, 60]),
                              "travel_miles": rng.choice([0, 8.5, 30]),
                              "addons": [a.id for a in t.addons if rng.random() < 0.4]}
            if kind == "pro":
                c["log"] = [r.__dict__ for r in rand_log(rng, t, rng.choice([0, 3, 8, 15, 40]))]
            cases.append(c)
    return cases


# ---------------- expected values (reference model) ----------------

def expected(case):
    t = load_trade(case["trade"])
    s = setup_from(case["setup"])
    r0 = {j.id: case["my_rate"].get(j.id, j.rate) for j in t.job_types}
    out = {}
    pro = case["kind"] == "pro"
    rows = [LogRow(**r) for r in case.get("log", [])]

    def rates_for(crew):
        if not pro:
            return r0
        return {j: calibrate(t, rows, j, crew, r0[j], PARAMS).rate_quote for j in r0}

    if "quick" in case:
        q = case["quick"]
        quote = Quote((Line(q["job"], q["units"], q["mods"]),), q["crew"], q["travel_min"],
                      q["travel_min"] * case["setup"]["MilesPerTravelMinute"])
        out["quick"] = price_quote(t, s, quote, rates_for(q["crew"]))
    if "model" in case:
        m = case["model"]
        quote = Quote(tuple(Line(l["job"], l["units"], l["mods"]) for l in m["lines"]), m["crew"],
                      m["travel_min"], m["travel_miles"], tuple(m["addons"]))
        out["model"] = price_quote(t, s, quote, rates_for(m["crew"]))
    if pro:
        out["cal"] = {f"{j}|{b}": calibrate(t, rows, j, b, r0[j], PARAMS) for j in r0 for b in (1, 2, 3)}
    return out


# ---------------- fill + recalc ----------------

def fill(template: Path, layout: dict, case: dict, dest: Path):
    t = load_trade(case["trade"])
    label = {j.id: j.label for j in t.job_types}
    opt_label = {(m.id, o.id): o.label for m in t.modifiers for o in m.options}
    wb = openpyxl.load_workbook(template)
    ws = wb["Setup"]
    for k, cell in layout["setup"].items():
        ws[cell] = case["setup"][k]
    for j, v in case["my_rate"].items():
        ws[layout["my_rate"][j]] = v
    if "quick" in case:
        ws, L, q = wb["Quote at the curb"], layout["quick"], case["quick"]
        ws[L["job"]], ws[L["units"]], ws[L["crew"]], ws[L["travel_min"]] = label[q["job"]], q["units"], q["crew"], q["travel_min"]
        for m, o in q["mods"].items():
            if m in L:
                ws[L[m]] = opt_label[(m, o)]
    if "model" in case:
        ws, L, m = wb["Model"], layout["model"], case["model"]
        ws[L["crew"]], ws[L["travel_min"]], ws[L["travel_miles"]] = m["crew"], m["travel_min"], m["travel_miles"]
        for ln, cells in zip(m["lines"], L["lines"]):
            ws[cells["job"]], ws[cells["units"]] = label[ln["job"]], ln["units"]
            for mid, oid in ln["mods"].items():
                ws[cells["mods"][mid]] = opt_label[(mid, oid)]
        for a in m["addons"]:
            ws[L["addons"][a]] = "Y"
    if "log" in case:
        ws, L = wb["Job Log"], layout["log"]
        cols = L["cols"]
        for i, r in enumerate(case["log"]):
            row = L["first_row"] + i
            ws[f"{cols['job']}{row}"] = label[r["job_type"]]
            ws[f"{cols['units']}{row}"] = r["units"]
            ws[f"{cols['crew']}{row}"] = r["crew_size"]
            ws[f"{cols['onsite']}{row}"] = r["onsite_minutes"]
            if r["setup_minutes"] is not None:
                ws[f"{cols['setup']}{row}"] = r["setup_minutes"]
            ws[f"{cols['source']}{row}"] = "Past" if r["source"] == "past" else "Live"
            if r["exclude"]:
                ws[f"{cols['exclude']}{row}"] = "Y"
            for mid, oid in r["modifiers"].items():
                ws[f"{cols['mods'][mid]}{row}"] = opt_label[(mid, oid)]
    wb.save(dest)


@pytest.fixture(scope="session")
def computed(tmp_path_factory):
    if not shutil.which("soffice"):
        pytest.skip("LibreOffice not installed")
    base = tmp_path_factory.mktemp("wb")
    tmpl = {}
    for trade in TRADES:
        for ed in ("core", "pro"):
            x, lay = build(trade, ed, base / "tmpl")
            tmpl[(trade, ed)] = (x, json.loads(lay.read_text()))
    cases = make_cases()
    src = base / "cases"
    src.mkdir()
    for c in cases:
        key = (c["trade"], "pro" if c["kind"] == "pro" else "core")
        fill(tmpl[key][0], tmpl[key][1], c, src / f"{c['id']}.xlsx")
    out = base / "out"
    files = sorted(str(p) for p in src.glob("*.xlsx"))
    for i in range(0, len(files), 60):   # one long argv makes LibreOffice stop early
        subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(out),
                        *files[i:i + 60]], check=True, capture_output=True, timeout=1500)
    missing = [f for f in files if not (out / Path(f).name).exists()]
    assert not missing, f"LibreOffice did not convert {len(missing)} files, e.g. {missing[:3]}"
    return cases, tmpl, out


def val(ws, cell):
    return ws[cell].value


def check_result(ws, out_cells, exp, where):
    if exp is None:
        assert val(ws, out_cells["P"]) in (None, ""), f"{where}: expected empty price"
        return
    got_p = val(ws, out_cells["P"])
    assert isinstance(got_p, (int, float)), f"{where}: price not numeric: {got_p!r}"
    assert got_p == pytest.approx(exp.price, abs=1e-6), f"{where}: price"
    assert val(ws, out_cells["PIH"]) == pytest.approx(exp.profit_per_hour, rel=1e-9, abs=1e-6), f"{where}: profit/h"
    if "W" in out_cells:
        assert val(ws, out_cells["W"]) == pytest.approx(exp.walk_away, rel=1e-9, abs=1e-6), f"{where}: walk-away"
    if "C" in out_cells:
        assert val(ws, out_cells["C"]) == pytest.approx(exp.cost, rel=1e-9, abs=1e-6), f"{where}: cost"


def test_case_count(computed):
    cases, _, _ = computed
    assert len(cases) >= 200 * len(TRADES)


@pytest.mark.parametrize("idx", range(sum(N_CASES.values()) * len(TRADES)))
def test_parity(computed, idx):
    cases, tmpl, out = computed
    c = cases[idx]
    layout = tmpl[(c["trade"], "pro" if c["kind"] == "pro" else "core")][1]
    wb = openpyxl.load_workbook(out / f"{c['id']}.xlsx", data_only=True)
    exp = expected(c)
    if "quick" in c:
        check_result(wb["Quote at the curb"], layout["quick"]["out"], exp["quick"], f"{c['id']} quick")
    if "model" in c:
        check_result(wb["Model"], layout["model"]["out"], exp["model"], f"{c['id']} model")
    if "cal" in exp:
        ws = wb["Calibration"]
        for key, e in exp["cal"].items():
            cells = layout["cal"][key]
            assert val(ws, cells["neff"]) == pytest.approx(e.n_eff), f"{c['id']} {key} n_eff"
            assert val(ws, cells["m"]) == pytest.approx(e.median, rel=1e-9, abs=1e-9), f"{c['id']} {key} median"
            assert val(ws, cells["rq"]) == pytest.approx(e.rate_quote, rel=1e-9), f"{c['id']} {key} r_q"
            assert val(ws, cells["label"]) == e.label, f"{c['id']} {key} label"
