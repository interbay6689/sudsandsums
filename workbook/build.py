"""Build the Core and Pro workbooks for one trade from its YAML spec.

    python -m workbook.build pressure_washing            # test mode, both editions
    python -m workbook.build pressure_washing --release  # blocked until rates are reviewed
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter as col
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from engine.spec import ROOT, Trade, load_engine_params, load_trade

from . import formulas
from .formulas import f, round_up_price

# ---- brand (approved palette) ----
BLUE, AQUA, GREEN, CITRUS, LEMON = "0B5FA5", "7DD3E8", "15803D", "C2410C", "FDE047"
INK, SLATE, PAPER, LINE = "0F1E2E", "526173", "F5FAFC", "D6E6EE"
INPUT_FILL = PatternFill("solid", fgColor="E3F6FA")   # light Suds Aqua tint
HEAD_FILL = PatternFill("solid", fgColor=BLUE)
HELPER_FILL = PatternFill("solid", fgColor=PAPER)
FONT = "Inter"
THIN = Side(style="thin", color=LINE)
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

LINES = 10          # Model sheet quote lines
LOG_ROWS = {"core": 200, "pro": 1000}
FIRST_LINE = 7      # first quote line row on Model

DEFAULT_SETUP = {   # starting values the buyer overwrites on Setup
    "Wage": 20, "Burden": 0.15, "VehiclePerMile": 0.70, "MilesPerTravelMinute": 0.5,
    "OverheadMonthly": 800, "BillableHours": 120, "TargetMargin": 0.35,
    "JobMinimum": 150, "MinProfitHour": 25,
}


class Book:
    def __init__(self, trade: Trade, edition: str, params: dict):
        self.t, self.ed, self.p = trade, edition, params
        self.pro = edition == "pro"
        self.wb = Workbook()
        self.layout: dict = {"trade": trade.trade, "edition": edition, "version": trade.version}

    # ---------- helpers ----------
    def name(self, nm: str, sheet: str, ref: str):
        self.wb.defined_names[nm] = DefinedName(nm, attr_text=f"'{sheet}'!{ref}")

    @staticmethod
    def style_input(c, numfmt=None):
        c.fill, c.border = INPUT_FILL, BOX
        c.protection = Protection(locked=False)
        c.font = Font(name=FONT, color=INK)
        if numfmt:
            c.number_format = numfmt

    @staticmethod
    def head(ws, row, labels, start=1):
        for i, lab in enumerate(labels):
            c = ws.cell(row, start + i, lab)
            c.fill, c.font = HEAD_FILL, Font(name=FONT, bold=True, color="FFFFFF")
            c.alignment = Alignment(wrap_text=True, vertical="center")

    @staticmethod
    def title(ws, text, sub=None):
        ws["A1"] = text
        ws["A1"].font = Font(name=FONT, size=16, bold=True, color=BLUE)
        if sub:
            ws["A2"] = sub
            ws["A2"].font = Font(name=FONT, size=10, color=SLATE)

    def dv_list(self, ws, ref_name, cells):
        dv = DataValidation(type="list", formula1=f"={ref_name}", allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(cells)

    # ---------- Spec (hidden) ----------
    def sheet_spec(self):
        ws = self.wb.create_sheet("Spec")
        t, mods = self.t, self.t.modifiers
        hdr = ["job_id", "label", "unit", "rate", "material_per_unit", "setup_min"] + [f"applies_{m.id}" for m in mods]
        self.head(ws, 1, hdr)
        for i, j in enumerate(t.job_types, start=2):
            ws.cell(i, 1, j.id); ws.cell(i, 2, j.label); ws.cell(i, 3, j.unit)
            ws.cell(i, 4, j.rate); ws.cell(i, 5, j.material_cost_per_unit); ws.cell(i, 6, j.setup_minutes)
            for k, m in enumerate(mods):
                ws.cell(i, 7 + k, 1 if j.id in m.applies_to else 0)
        last = 1 + len(t.job_types)
        for nm, c in (("Spec_JobId", 1), ("Spec_JobLabel", 2), ("Spec_Rate", 4),
                      ("Spec_Material", 5), ("Spec_SetupMin", 6)):
            self.name(nm, "Spec", f"${col(c)}$2:${col(c)}${last}")
        for k, m in enumerate(mods):
            self.name(f"Spec_Apply_{m.id}", "Spec", f"${col(7 + k)}$2:${col(7 + k)}${last}")

        c0 = 8 + len(mods)
        for k, m in enumerate(mods):
            cl, cf = c0 + 2 * k, c0 + 2 * k + 1
            self.head(ws, 1, [f"{m.id}_label", f"{m.id}_factor"], start=cl)
            for i, o in enumerate(m.options, start=2):
                ws.cell(i, cl, o.label); ws.cell(i, cf, o.factor)
            end = 1 + len(m.options)
            self.name(f"Opt_{m.id}_Label", "Spec", f"${col(cl)}$2:${col(cl)}${end}")
            self.name(f"Opt_{m.id}_Factor", "Spec", f"${col(cf)}$2:${col(cf)}${end}")

        ca = c0 + 2 * len(mods) + 1
        self.head(ws, 1, ["addon_label", "addon_minutes", "addon_cost"], start=ca)
        for i, a in enumerate(t.addons, start=2):
            ws.cell(i, ca, a.label); ws.cell(i, ca + 1, a.minutes); ws.cell(i, ca + 2, a.cost)
        end = max(2, 1 + len(t.addons))
        for nm, c in (("Spec_AddonLabel", ca), ("Spec_AddonMin", ca + 1), ("Spec_AddonCost", ca + 2)):
            self.name(nm, "Spec", f"${col(c)}$2:${col(c)}${end}")

        # engine parameters (editable by reviewers, read by every formula)
        cp = ca + 4
        c, pr = self.p["calibration"], self.p["pricing"]
        params = [("Param_RoundTo", pr["round_to"]), ("Param_K", c["prior_strength_k"]), ("Param_Z", c["z"]),
                  ("Param_DeltaMax", c["delta_max"]), ("Param_PastWeight", c["past_weight"]),
                  ("Param_Window", c["window"]), ("Param_MadK", c["mad_k"]), ("Param_MadScale", c["mad_scale"]),
                  ("Param_MadFloor", c["mad_floor_pct"]), ("Param_MinNFilter", c["min_n_filter"]),
                  ("Param_MinNeffMargin", c["min_neff_margin"]), ("Param_CalNeff", c["calibrated_neff"]),
                  ("Param_FallbackNeff", c["segment_fallback_neff"])]
        self.head(ws, 1, ["param", "value"], start=cp)
        for i, (nm, v) in enumerate(params, start=2):
            ws.cell(i, cp, nm); ws.cell(i, cp + 1, v)
            self.name(nm, "Spec", f"${col(cp + 1)}${i}")
        ws.sheet_state = "hidden"

    # ---------- Setup ----------
    def sheet_setup(self):
        ws = self.wb.create_sheet("Setup")
        self.title(ws, "Setup: your costs and targets", "Fill the blue cells once. Every quote uses them.")
        rows = [("Wage", "Hourly wage per crew member ($)", "$#,##0.00"),
                ("Burden", "Payroll taxes and insurance (% of wage)", "0%"),
                ("VehiclePerMile", "Vehicle cost per mile ($)", "$0.00"),
                ("MilesPerTravelMinute", "Miles per travel minute (quick quotes)", "0.00"),
                ("OverheadMonthly", "Monthly overhead ($)", "$#,##0"),
                ("BillableHours", "Billable hours per month", "0"),
                ("TargetMargin", "Target profit margin", "0%"),
                ("JobMinimum", "Job minimum ($)", "$#,##0")]
        if self.pro:
            rows.append(("MinProfitHour", "Minimum profit per hour for walk-away price ($)", "$#,##0"))
        self.layout["setup"] = {}
        for i, (nm, label, fmt) in enumerate(rows, start=4):
            ws.cell(i, 1, label).font = Font(name=FONT, color=INK)
            c = ws.cell(i, 2, DEFAULT_SETUP[nm])
            self.style_input(c, fmt)
            self.name(f"Set_{nm}", "Setup", f"$B${i}")
            self.layout["setup"][nm] = f"B{i}"
        r = 4 + len(rows) + 2
        ws.cell(r, 1, "Production rates (units per person-hour). Leave 'My rate' blank to use the base rate.").font = \
            Font(name=FONT, bold=True, color=BLUE)
        self.head(ws, r + 1, ["Job type", "Unit", "Base rate", "My rate", "Rate used", "job_id"])
        first = r + 2
        self.layout["my_rate"] = {}
        for i, j in enumerate(self.t.job_types, start=first):
            ws.cell(i, 1, j.label); ws.cell(i, 2, j.unit)
            ws.cell(i, 3, f(f'XLOOKUP(F{i},Spec_JobId,Spec_Rate)'))
            self.style_input(ws.cell(i, 4), "0.0")
            ws.cell(i, 5, f(f'IF(D{i}="",C{i},D{i})')).number_format = "0.0"
            ws.cell(i, 6, j.id).font = Font(name=FONT, color=SLATE, size=8)
            self.layout["my_rate"][j.id] = f"D{i}"
        last = first + len(self.t.job_types) - 1
        self.name("Setup_JobId", "Setup", f"$F${first}:$F${last}")
        self.name("Setup_R0", "Setup", f"$E${first}:$E${last}")
        ws.column_dimensions["A"].width = 52
        ws.column_dimensions["B"].width = 14
        ws.column_dimensions["F"].hidden = True

    # ---------- shared line formulas ----------
    def rate_expr(self, job_id_cell, crew_cell):
        if self.pro:
            return f'XLOOKUP({job_id_cell}&"|"&MIN(MAX(INT({crew_cell}),1),3),Cal_Key,Cal_Rq)'
        return f"XLOOKUP({job_id_cell},Setup_JobId,Setup_R0)"

    def factor_expr(self, job_id_cell, mod_cells: dict):
        parts = []
        for m in self.t.modifiers:
            cell = mod_cells.get(m.id)
            if cell is None:
                continue
            parts.append(f'IF(AND(XLOOKUP({job_id_cell},Spec_JobId,Spec_Apply_{m.id},0)=1,{cell}<>""),'
                         f'XLOOKUP({cell},Opt_{m.id}_Label,Opt_{m.id}_Factor,1),1)')
        return "*".join(parts) if parts else "1"

    # ---------- Model ----------
    def sheet_model(self):
        ws = self.wb.create_sheet("Model")
        mods = self.t.modifiers
        self.title(ws, f"{self.t.label}: detailed quote", "Up to 10 lines plus add-ons. Blue cells are inputs.")
        ws["A3"], ws["A4"], ws["A5"] = "Crew size", "Travel minutes (round trip)", "Travel miles (round trip)"
        for a, v, fmt in (("B3", 1, "0"), ("B4", 0, "0"), ("B5", 0, "0.0")):
            ws[a] = v
            self.style_input(ws[a], fmt)
        self.layout["model"] = {"crew": "B3", "travel_min": "B4", "travel_miles": "B5", "lines": [], "addons": {}}

        hdr = ["Job type", "Units"] + [m.label for m in mods] + ["job_id", "factor", "rate", "person_h", "setup_min", "materials"]
        self.head(ws, FIRST_LINE - 1, hdr)
        nm = len(mods)
        cj, cfac, crate, ch, cs, cmat = (col(3 + nm + k) for k in range(6))
        for r in range(FIRST_LINE, FIRST_LINE + LINES):
            self.style_input(ws[f"A{r}"]); self.style_input(ws[f"B{r}"], "#,##0")
            mod_cells = {}
            for k, m in enumerate(mods):
                c = f"{col(3 + k)}{r}"
                self.style_input(ws[c])
                self.dv_list(ws, f"Opt_{m.id}_Label", c)
                mod_cells[m.id] = c
            self.dv_list(ws, "Spec_JobLabel", f"A{r}")
            active = f'AND({cj}{r}<>"",N(B{r})>0)'
            ws[f"{cj}{r}"] = f(f'IF(A{r}="","",XLOOKUP(A{r},Spec_JobLabel,Spec_JobId,""))')
            ws[f"{cfac}{r}"] = f(f'IF({cj}{r}="",1,{self.factor_expr(f"{cj}{r}", mod_cells)})')
            ws[f"{crate}{r}"] = f(f'IF({cj}{r}="","",{self.rate_expr(f"{cj}{r}", "$B$3")})')
            ws[f"{ch}{r}"] = f(f'IF({active},B{r}*{cfac}{r}/{crate}{r},0)')
            ws[f"{cs}{r}"] = f(f'IF({active},XLOOKUP({cj}{r},Spec_JobId,Spec_SetupMin),0)')
            ws[f"{cmat}{r}"] = f(f'IF({active},B{r}*XLOOKUP({cj}{r},Spec_JobId,Spec_Material),0)')
            for c in (cj, cfac, crate, ch, cs, cmat):
                ws[f"{c}{r}"].fill = HELPER_FILL
                ws[f"{c}{r}"].font = Font(name=FONT, color=SLATE, size=9)
            self.layout["model"]["lines"].append({"job": f"A{r}", "units": f"B{r}",
                                                  "mods": {m: c for m, c in mod_cells.items()}})
        lr = FIRST_LINE + LINES - 1
        rng = lambda c: f"{c}{FIRST_LINE}:{c}{lr}"

        ar = lr + 3
        ws[f"A{ar - 1}"] = "Add-ons (Y to include)"
        ws[f"A{ar - 1}"].font = Font(name=FONT, bold=True, color=BLUE)
        for i, a in enumerate(self.t.addons):
            r = ar + i
            ws[f"A{r}"] = a.label
            self.style_input(ws[f"B{r}"])
            ws[f"C{r}"] = f(f'IF(UPPER(B{r})="Y",XLOOKUP(A{r},Spec_AddonLabel,Spec_AddonMin),0)')
            ws[f"D{r}"] = f(f'IF(UPPER(B{r})="Y",XLOOKUP(A{r},Spec_AddonLabel,Spec_AddonCost),0)')
            self.layout["model"]["addons"][a.id] = f"B{r}"
        aend = ar + max(len(self.t.addons), 1) - 1

        # results
        sr = aend + 3
        res = [("H", "Person-hours", f"SUM({rng(ch)})+SUM(C{ar}:C{aend})/60", "0.00"),
               ("D", "Hours on site", f"B{sr}/B3+MAX({rng(cs)})/60", "0.00"),
               ("T", "Hours incl. travel", f"B{sr + 1}+B4/60", "0.00"),
               ("L", "Paid crew hours", f"B3*B{sr + 2}", "0.00"),
               ("C", "Job cost", f"B{sr + 3}*Set_Wage*(1+Set_Burden)+SUM({rng(cmat)})+SUM(D{ar}:D{aend})"
                                 f"+B5*Set_VehiclePerMile+B{sr + 2}*IF(Set_BillableHours>0,Set_OverheadMonthly/Set_BillableHours,0)",
                "$#,##0.00"),
               ("ACTIVE", "Has work", f'IF(OR(SUM({rng(ch)})>0,SUM(C{ar}:C{aend})>0),1,0)', "0"),
               ("P", "Recommended price",
                f'IF(B{sr + 5}=0,"",{round_up_price(f"MAX(Set_JobMinimum,B{sr + 4}/(1-Set_TargetMargin))")})', "$#,##0"),
               ("PIH", "Profit per hour", f'IF(B{sr + 6}="","",(B{sr + 6}-B{sr + 4})/B{sr + 2})', "$#,##0.00")]
        if self.pro:
            res.append(("W", "Walk-away price", f'IF(B{sr + 5}=0,"",B{sr + 4}+Set_MinProfitHour*B{sr + 2})', "$#,##0.00"))
        self.layout["model"]["out"] = {}
        for i, (key, label, expr, fmt) in enumerate(res):
            r = sr + i
            ws[f"A{r}"] = label
            ws[f"B{r}"] = f(expr)
            ws[f"B{r}"].number_format = fmt
            self.layout["model"]["out"][key] = f"B{r}"
        pr = self.layout["model"]["out"]["P"]
        ws[pr].font = Font(name=FONT, size=18, bold=True, color=GREEN)
        ws.column_dimensions["A"].width = 34
        self.name("Model_Price", "Model", f"${pr[0]}${pr[1:]}")

    # ---------- Quote at the curb ----------
    def sheet_quick(self):
        ws = self.wb.create_sheet("Quote at the curb", 0)
        self.title(ws, "Quote at the curb", "Six fields. One price.")
        q_mods = [m for m in self.t.quote_fields if m in {x.id for x in self.t.modifiers}]
        fields = [("job", "Job type"), ("units", "Units")] + [(m, self.t.modifier(m).label) for m in q_mods] + \
                 [("crew", "Crew size"), ("travel_min", "Travel minutes (round trip)")]
        self.layout["quick"] = {}
        for i, (key, label) in enumerate(fields, start=4):
            ws[f"A{i}"] = label
            self.style_input(ws[f"B{i}"])
            self.layout["quick"][key] = f"B{i}"
        L = self.layout["quick"]
        ws[L["crew"]], ws[L["travel_min"]] = 1, 0
        self.dv_list(ws, "Spec_JobLabel", L["job"])
        for m in q_mods:
            self.dv_list(ws, f"Opt_{m}_Label", L[m])

        # helper column E (hidden)
        jid, fac, rate = "E4", "E5", "E6"
        ws[jid] = f(f'IF({L["job"]}="","",XLOOKUP({L["job"]},Spec_JobLabel,Spec_JobId,""))')
        ws[fac] = f(f'IF({jid}="",1,{self.factor_expr(jid, {m: L[m] for m in q_mods})})')
        ws[rate] = f(f'IF({jid}="","",{self.rate_expr(jid, L["crew"])})')
        active = f'AND({jid}<>"",N({L["units"]})>0)'
        ws["E7"] = f(f'IF({active},{L["units"]}*{fac}/{rate},0)')                         # H
        ws["E8"] = f(f'IF({active},E7/{L["crew"]}+XLOOKUP({jid},Spec_JobId,Spec_SetupMin)/60,0)')  # D
        ws["E9"] = f(f'E8+{L["travel_min"]}/60')                                            # T
        ws["E10"] = f(f'{L["crew"]}*E9')                                                     # L
        ws["E11"] = f(f'IF({active},E10*Set_Wage*(1+Set_Burden)+{L["units"]}*XLOOKUP({jid},Spec_JobId,Spec_Material)'
                      f'+{L["travel_min"]}*Set_MilesPerTravelMinute*Set_VehiclePerMile'
                      f'+E9*IF(Set_BillableHours>0,Set_OverheadMonthly/Set_BillableHours,0),0)')  # C
        out = 4 + len(fields) + 1
        ws[f"A{out}"] = "Price"
        ws[f"B{out}"] = f(f'IF({active},{round_up_price("MAX(Set_JobMinimum,E11/(1-Set_TargetMargin))")},"")')
        ws[f"B{out}"].number_format = "$#,##0"
        ws[f"B{out}"].font = Font(name=FONT, size=28, bold=True, color=GREEN)
        ws[f"A{out + 1}"] = "Profit per hour"
        ws[f"B{out + 1}"] = f(f'IF(B{out}="","",(B{out}-E11)/E9)')
        ws[f"B{out + 1}"].number_format = "$#,##0.00"
        self.layout["quick"]["out"] = {"P": f"B{out}", "PIH": f"B{out + 1}", "C": "E11"}
        if self.pro:
            ws[f"A{out + 2}"] = "Walk-away price"
            ws[f"B{out + 2}"] = f(f'IF(B{out}="","",E11+Set_MinProfitHour*E9)')
            ws[f"B{out + 2}"].number_format = "$#,##0.00"
            self.layout["quick"]["out"]["W"] = f"B{out + 2}"
        else:
            ws[f"A{out + 2}"] = "Job minimum"
            ws[f"B{out + 2}"] = f("Set_JobMinimum")
        ws.column_dimensions["A"].width = 30
        ws.column_dimensions["B"].width = 26
        ws.column_dimensions["E"].hidden = True

    # ---------- Job Log ----------
    def sheet_log(self):
        ws = self.wb.create_sheet("Job Log")
        mods = self.t.modifiers
        n = LOG_ROWS[self.ed]
        last = n + 1
        if not self.pro:
            self.head(ws, 1, ["Date", "Client", "Job type", "Units", "Estimated minutes", "Actual minutes", "Difference"])
            for r in range(2, last + 1):
                for c in "ABCDEF":
                    self.style_input(ws[f"{c}{r}"])
                ws[f"G{r}"] = f(f'IF(OR(E{r}="",F{r}=""),"",F{r}/E{r}-1)')
                ws[f"G{r}"].number_format = "+0%;-0%"
            self.dv_list(ws, "Spec_JobLabel", f"C2:C{last}")
            return

        inputs = ["Date", "Client", "Job type", "Units"] + [m.label for m in mods] + \
                 ["Crew size", "Minutes on site", "Setup minutes (optional)", "Travel minutes", "Source",
                  "Exclude (Y)", "Quoted price", "Revenue"]
        helpers = ["job_id", "factor", "rate", "valid", "bucket", "seg_key", "weight", "in_win_seg", "in_win_job",
                   "dev_seg", "dev_job"]
        self.head(ws, 1, inputs + helpers)
        ni = len(inputs)
        C = {name: col(i + 1) for i, name in enumerate(inputs)}
        H = {name: col(ni + i + 1) for i, name in enumerate(helpers)}
        mcols = {m.id: col(5 + k) for k, m in enumerate(mods)}
        self.layout["log"] = {"first_row": 2, "rows": n, "cols": {
            "job": C["Job type"], "units": C["Units"], "crew": C["Crew size"], "onsite": C["Minutes on site"],
            "setup": C["Setup minutes (optional)"], "source": C["Source"], "exclude": C["Exclude (Y)"],
            "mods": mcols}}
        sentinel = last + 1   # blank row so "rows below" ranges never invert
        for r in range(2, last + 1):
            for name in inputs:
                self.style_input(ws[f"{C[name]}{r}"])
            j, u, cr, on, su = (f"{C[k]}{r}" for k in ("Job type", "Units", "Crew size", "Minutes on site",
                                                         "Setup minutes (optional)"))
            jid, fac, rate, val, bkt, seg, wt = (f"{H[k]}{r}" for k in helpers[:7])
            setup = f'IF({su}="",XLOOKUP({jid},Spec_JobId,Spec_SetupMin,0),{su})'
            ws[jid] = f(f'IF({j}="","",XLOOKUP({j},Spec_JobLabel,Spec_JobId,""))')
            ws[fac] = f(f'IF({jid}="",1,{self.factor_expr(jid, {m: f"{c}{r}" for m, c in mcols.items()})})')
            ws[val] = f(f'IF(AND({jid}<>"",N({u})>0,N({cr})>=1,N({on})-{setup}>0,'
                        f'UPPER({C["Exclude (Y)"]}{r})<>"Y"),1,0)')
            ws[rate] = f(f'IF({val}=1,{u}*{fac}/({cr}*(N({on})-{setup})/60),0)')  # 0 keeps array math numeric
            ws[bkt] = f(f'IF({val}=1,MIN(MAX(INT({cr}),1),3),"")')
            ws[seg] = f(f'IF({val}=1,{jid}&"|"&{bkt},"")')
            ws[wt] = f(f'IF({val}=1,IF({C["Source"]}{r}="Past",Param_PastWeight,1),0)')
            below = lambda h: f"${h}${r + 1}:${h}${sentinel}"
            ws[f"{H['in_win_seg']}{r}"] = f(f'IF({val}=1,IF(COUNTIFS({below(H["seg_key"])},{seg},'
                                            f'{below(H["valid"])},1)<Param_Window,1,0),0)')
            ws[f"{H['in_win_job']}{r}"] = f(f'IF({val}=1,IF(COUNTIFS({below(H["job_id"])},{jid},'
                                            f'{below(H["valid"])},1)<Param_Window,1,0),0)')
            # absolute deviation from the window median, per row (keeps aggregates free of array arithmetic)
            ws[f"{H['dev_seg']}{r}"] = f(f'IF({H["in_win_seg"]}{r}=1,ABS({rate}-XLOOKUP({seg},Cal_Key,Cal_SegMed)),0)')
            ws[f"{H['dev_job']}{r}"] = f(f'IF({H["in_win_job"]}{r}=1,ABS({rate}-XLOOKUP({jid}&"|1",Cal_Key,Cal_PoolMed)),0)')
            for h in helpers:
                ws[f"{H[h]}{r}"].fill = HELPER_FILL
                ws[f"{H[h]}{r}"].font = Font(name=FONT, color=SLATE, size=9)
        for h in helpers:                       # internal columns: hidden, still recalculated
            ws.column_dimensions[H[h]].hidden = True
        for name, width in (("Date", 11), ("Client", 18), ("Job type", 30)):
            ws.column_dimensions[C[name]].width = width
        ws.freeze_panes = "A2"
        self.dv_list(ws, "Spec_JobLabel", f"{C['Job type']}2:{C['Job type']}{last}")
        for m, c in mcols.items():
            self.dv_list(ws, f"Opt_{m}_Label", f"{c}2:{c}{last}")
        src = DataValidation(type="list", formula1='"Live,Past"', allow_blank=True)
        ws.add_data_validation(src)
        src.add(f"{C['Source']}2:{C['Source']}{last}")
        for nm, h in (("Log_JobId", "job_id"), ("Log_Rate", "rate"), ("Log_SegKey", "seg_key"),
                      ("Log_Weight", "weight"), ("Log_InWinSeg", "in_win_seg"), ("Log_InWinJob", "in_win_job"),
                      ("Log_DevSeg", "dev_seg"), ("Log_DevJob", "dev_job")):
            self.name(nm, "Job Log", f"${H[h]}$2:${H[h]}${last}")

    # ---------- Calibration (Pro) ----------
    def sheet_calibration(self):
        ws = self.wb.create_sheet("Calibration")
        self.title(ws, "Calibration: your real production rates",
                   "Updates itself from the Job Log. Preliminary until enough jobs are logged.")
        hdr = ["key", "Job type", "Crew", "Base rate",
               "seg_n", "seg_med", "seg_mad", "seg_m", "seg_neff",
               "pool_n", "pool_med", "pool_mad", "pool_m", "pool_neff",
               "Jobs used", "Effective jobs", "Your median rate", "mad", "Blended rate", "Margin", "Quote rate", "Status",
               "job_id"]
        self.head(ws, 4, hdr)
        first = 5
        r = first
        self.layout["cal"] = {}

        def block(r, keycol, keyval, win, dev, c_n, c_med, c_mad, c_m, c_neff):
            cond = f"({keycol}={keyval})*({win}=1)"
            ws[f"{c_n}{r}"] = f(f"COUNTIFS({keycol},{keyval},{win},1)")
            ws[f"{c_med}{r}"] = f(f"IF({c_n}{r}=0,0,MEDIAN(FILTER(Log_Rate,{cond})))")
            ws[f"{c_mad}{r}"] = f(f"IF({c_n}{r}=0,0,MAX(Param_MadFloor*{c_med}{r},MEDIAN(FILTER({dev},{cond}))))")
            keep = (f"{cond}*((({dev}<=Param_MadK*Param_MadScale*{c_mad}{r})"
                    f"+({c_n}{r}<Param_MinNFilter))>0)")
            ws[f"{c_m}{r}"] = f(f"IF({c_n}{r}=0,0,MEDIAN(FILTER(Log_Rate,{keep})))")
            ws[f"{c_neff}{r}"] = f(f"IF({c_n}{r}=0,0,SUMPRODUCT(Log_Weight*{keep}))")

        for j in self.t.job_types:
            for b in (1, 2, 3):
                ws[f"A{r}"] = f'{j.id}|{b}'
                ws[f"B{r}"] = j.label
                ws[f"C{r}"] = "3+" if b == 3 else str(b)
                ws[f"C{r}"].alignment = Alignment(horizontal="center")
                ws[f"W{r}"] = j.id
                ws[f"D{r}"] = f(f"XLOOKUP(W{r},Setup_JobId,Setup_R0)")
                block(r, "Log_SegKey", f"A{r}", "Log_InWinSeg", "Log_DevSeg", "E", "F", "G", "H", "I")
                block(r, "Log_JobId", f"W{r}", "Log_InWinJob", "Log_DevJob", "J", "K", "L", "M", "N")
                use_seg = f"I{r}>=Param_FallbackNeff"
                ws[f"O{r}"] = f(f"IF({use_seg},E{r},J{r})")
                ws[f"P{r}"] = f(f"IF({use_seg},I{r},N{r})")
                ws[f"Q{r}"] = f(f"IF({use_seg},H{r},M{r})")
                ws[f"R{r}"] = f(f"IF({use_seg},G{r},L{r})")
                ws[f"S{r}"] = f(f"(P{r}*Q{r}+Param_K*D{r})/(P{r}+Param_K)")
                ws[f"T{r}"] = f(f"IF(P{r}<Param_MinNeffMargin,0,MIN(Param_DeltaMax,"
                                f"Param_Z*IF(Q{r}=0,0,Param_MadScale*R{r}/Q{r})/SQRT(P{r})))")
                ws[f"U{r}"] = f(f"S{r}*(1-T{r})")
                ws[f"V{r}"] = f(f'IF(P{r}=0,"Base rate",IF(P{r}<Param_CalNeff,"Preliminary","Calibrated"))')
                ws[f"T{r}"].number_format = "0.0%"
                for c in "DFGHKLMQRSU":
                    ws[f"{c}{r}"].number_format = "0.0"
                self.layout["cal"][f"{j.id}|{b}"] = {"n": f"O{r}", "neff": f"P{r}", "m": f"Q{r}",
                                                     "rb": f"S{r}", "delta": f"T{r}", "rq": f"U{r}", "label": f"V{r}"}
                r += 1
        last = r - 1
        self.name("Cal_Key", "Calibration", f"$A${first}:$A${last}")
        self.name("Cal_Rq", "Calibration", f"$U${first}:$U${last}")
        self.name("Cal_SegMed", "Calibration", f"$F${first}:$F${last}")
        self.name("Cal_PoolMed", "Calibration", f"$K${first}:$K${last}")
        for c in ("A", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "R", "W"):
            ws.column_dimensions[c].hidden = True
        ws.column_dimensions["B"].width = 34
        ws.column_dimensions["V"].width = 13
        for c in "OPQSTU":
            ws.column_dimensions[c].width = 11

    # ---------- Quote Sheet + Start Here ----------
    def sheet_quote_doc(self):
        ws = self.wb.create_sheet("Quote Sheet")
        self.title(ws, "Service Quote")
        rows = [("Client", ""), ("Address", ""), ("Date", ""), ("Service", self.t.label)]
        for i, (k, v) in enumerate(rows, start=4):
            ws[f"A{i}"] = k
            self.style_input(ws[f"B{i}"])
            if v:
                ws[f"B{i}"] = v
        ws["A10"] = "Total"
        ws["B10"] = f("Model_Price")
        ws["B10"].number_format = "$#,##0"
        ws["B10"].font = Font(name=FONT, size=20, bold=True, color=INK)
        ws["A12"] = "Valid for 30 days."
        ws.column_dimensions["A"].width = 18
        ws.column_dimensions["B"].width = 40

    def sheet_start(self):
        ws = self.wb.active
        ws.title = "Start Here"
        edition = "Pro" if self.pro else "Core"
        self.title(ws, f"Suds & Sums · {self.t.label} {edition}",
                   f"Version {self.t.version}. Requires Excel 2021, Excel 365 or Google Sheets.")
        steps = ["1. Open Setup and replace the blue cells with your own costs.",
                 "2. Use 'Quote at the curb' for a fast price on site.",
                 "3. Use Model for multi-part jobs and add-ons, then print the Quote Sheet.",
                 "4. Log every job in Job Log: minutes on site, crew size, units."]
        if self.pro:
            steps.append("5. Calibration turns your Job Log into your own production rates. "
                         "Enter 10 past jobs (Source = Past) to start calibrated on day one.")
        if self.t.mode == "test":
            ws["A3"] = "TEST BUILD: placeholder production rates. Not for sale."
            ws["A3"].font = Font(name=FONT, bold=True, color=CITRUS)
        for i, s in enumerate(steps, start=5):
            ws[f"A{i}"] = s
            ws[f"A{i}"].font = Font(name=FONT, color=INK)
            ws[f"A{i}"].alignment = Alignment(wrap_text=True, vertical="top")
        ws[f"A{len(steps) + 7}"] = ("These tools estimate prices from your inputs. "
                                    "They are not tax, legal or financial advice.")
        ws[f"A{len(steps) + 7}"].font = Font(name=FONT, size=9, color=SLATE)
        ws.column_dimensions["A"].width = 95

    def print_setup(self):
        for ws in self.wb.worksheets:
            ws.page_setup.orientation = "landscape" if ws.title in ("Job Log", "Calibration", "Model") else "portrait"
            ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
            ws.sheet_properties.pageSetUpPr.fitToPage = True
            ws.sheet_view.showGridLines = ws.title in ("Job Log", "Spec")
        log = self.wb["Job Log"]
        log.print_area = f"A1:{col(log.max_column)}41"     # header + 40 rows, not the whole log

    def protect(self):
        for ws in self.wb.worksheets:
            if ws.title in ("Spec",):
                continue
            ws.protection.sheet = True
            ws.protection.formatColumns = False
            ws.protection.formatRows = False

    def build(self, protect=True):
        self.sheet_start()
        self.sheet_spec()
        self.sheet_setup()
        if self.pro:
            self.sheet_log()
            self.sheet_calibration()
        self.sheet_quick()
        self.sheet_model()
        self.sheet_quote_doc()
        if not self.pro:
            self.sheet_log()
        order = ["Start Here", "Setup", "Quote at the curb", "Model", "Quote Sheet", "Job Log", "Calibration", "Spec"]
        self.wb._sheets.sort(key=lambda s: order.index(s.title))
        self.print_setup()
        if protect:
            self.protect()
        return self.wb


def build(trade: str, edition: str, out_dir: Path, mode: str = "test", protect=True,
          flavor: str = "excel") -> tuple[Path, Path]:
    t = load_trade(trade, mode)
    formulas.FLAVOR = flavor
    try:
        b = Book(t, edition, load_engine_params())
        wb = b.build(protect=protect)
    finally:
        formulas.FLAVOR = "excel"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = ("" if protect else "-unlocked") + ("-sheets" if flavor == "sheets" else "")
    xlsx = out_dir / f"{trade}-{edition}{suffix}.xlsx"
    wb.save(xlsx)
    lay = out_dir / f"{trade}-{edition}{suffix}.layout.json"
    lay.write_text(json.dumps(b.layout, indent=1))
    return xlsx, lay


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trade")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "dist"))
    a = ap.parse_args()
    mode = "release" if a.release else "test"
    for ed in ("core", "pro"):
        for prot in (True, False):
            x, _ = build(a.trade, ed, Path(a.out), mode, prot)
            print(x)
        x, _ = build(a.trade, ed, Path(a.out), mode, True, flavor="sheets")   # source of the Sheets template
        print(x)


if __name__ == "__main__":
    main()
