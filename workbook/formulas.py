"""The only place that writes formula text. Adds the file-level prefixes Excel requires
for post-2010 functions and LET parameters (without them Excel shows #NAME?)."""
from __future__ import annotations

import re

_FUNCS = {
    "LET": "_xlfn.LET",
    "FILTER": "_xlfn._xlws.FILTER",
    "XLOOKUP": "_xlfn.XLOOKUP",
}
_FUNC_RE = re.compile(r"(?<![\w.])(" + "|".join(_FUNCS) + r")\(")
_VAR_RE = re.compile(r"(?<![\w.])(v_\w+)")


# "excel": prefixes Excel needs in the file. "sheets": plain names, because Google Sheets'
# importer does not understand _xlfn._xlws.FILTER (verified 2026-12-16: #NAME? on import).
FLAVOR = "excel"


def f(expr: str) -> str:
    """Formula text as a user would type it -> text stored in the file.
    LET variables must be named v_<something>."""
    expr = expr.strip()
    if expr.startswith("="):
        expr = expr[1:]
    if FLAVOR == "sheets":
        return "=" + expr
    expr = _FUNC_RE.sub(lambda m: _FUNCS[m.group(1)] + "(", expr)
    expr = _VAR_RE.sub(lambda m: "_xlpm." + m.group(1), expr)
    return "=" + expr


def round_up_price(x: str, step_name: str = "Param_RoundTo") -> str:
    # mirrors engine.pricing.round_up: ceil(round(x/step, 9)) * step
    return f"CEILING(ROUND(({x})/{step_name},9),1)*{step_name}"
