"""YAML specs -> calculators/src/generated/<trade>.ts (do not edit the output by hand).

    python -m calculators.codegen            # test mode (placeholder rates)
    python -m calculators.codegen --release  # refuses any unreviewed value
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine.spec import ROOT, TRADES, load_engine_params, load_trade

OUT = ROOT / "calculators" / "src" / "generated"


def spec_dict(trade: str, mode: str) -> dict:
    t = load_trade(trade, mode)
    p = load_engine_params()["pricing"]
    return {
        "trade": t.trade, "label": t.label, "version": t.version, "mode": t.mode,
        "jobTypes": [{"id": j.id, "label": j.label, "unit": j.unit, "rate": j.rate,
                      "materialCostPerUnit": j.material_cost_per_unit, "setupMinutes": j.setup_minutes}
                     for j in t.job_types],
        "modifiers": [{"id": m.id, "label": m.label, "appliesTo": list(m.applies_to),
                       "options": [{"id": o.id, "label": o.label, "factor": o.factor} for o in m.options]}
                      for m in t.modifiers],
        "addons": [{"id": a.id, "label": a.label, "minutes": a.minutes, "cost": a.cost} for a in t.addons],
        "calculator": {"jobTypes": list(t.calculator_job_types), "modifiers": list(t.calculator_modifiers)},
        "pricing": {"roundTo": p["round_to"], "rangePct": p["range_pct"]},
    }


def camel(trade: str) -> str:
    head, *rest = trade.split("_")
    return head + "".join(w.title() for w in rest)


def generate(mode: str = "test", out: Path = OUT) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for trade in TRADES:
        body = json.dumps(spec_dict(trade, mode), indent=2)
        p = out / f"{trade}.ts"
        p.write_text(f"// GENERATED from specs/trades/{trade}.yaml by calculators/codegen.py. Do not edit.\n"
                     f'import type {{ TradeSpec }} from "../engine";\n\n'
                     f"export const {camel(trade)}: TradeSpec = {body};\n")
        paths.append(p)
    index = out / "index.ts"
    index.write_text("// GENERATED. Do not edit.\n" +
                     "".join(f'export {{ {camel(t)} }} from "./{t}";\n' for t in TRADES))
    paths.append(index)
    return paths


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", action="store_true")
    a = ap.parse_args()
    for p in generate("release" if a.release else "test"):
        print(p)
