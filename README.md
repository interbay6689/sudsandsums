# Suds & Sums

Pricing and profit tools for US cleaning businesses: Excel/Google Sheets workbooks (Core, Pro) and free web calculators.

One YAML spec per trade (`specs/trades/`) is the single source of truth. It generates the workbook, and later the web calculators, and both are tested against the Python reference model in `engine/`.

## Layout

| Path | What |
| --- | --- |
| `specs/` | Trade specs (YAML), JSON Schema, global engine parameters |
| `engine/` | Reference model: pricing and calibration |
| `workbook/` | XLSX generator (openpyxl) |
| `tests/engine/` | Property tests for the reference model |
| `tests/workbook/` | Parity: generated workbook recalculated in LibreOffice vs the reference model |
| `calculators/` | JS engine for the free web calculators, YAML→TS codegen, vitest parity (`npm test`) |
| `tests/fixtures/` | Shared fixtures generated from the reference model |

## Commands

```bash
pip install -e ".[test]"
python -m workbook.build pressure_washing            # test build (placeholder rates, marked "not for sale")
python -m workbook.build pressure_washing --release  # fails until reviewers fill every base_rate/factor
python -m pytest                                      # requires LibreOffice >= 24.8 on PATH
```

## Rules

- Base rates and modifier factors stay `null` until field reviewers approve them. Development uses `test_only_*` values; a release build refuses any `null`.
- Every formula returns a single value (no spills), and array work happens only inside FILTER, MEDIAN or SUMPRODUCT, so Excel 2021/365, Google Sheets and LibreOffice compute the same result.
- `workbook/formulas.py` is the only code that writes formula text. The `excel` flavor adds `_xlfn.` / `_xlpm.` prefixes; the `sheets` flavor writes plain names, because Google Sheets' importer shows `#NAME?` on `_xlfn._xlws.FILTER`. The `-sheets.xlsx` build is the source of the Google Sheets template.
- Google Sheets parity was checked on 2026-12-16: one Pro case per trade (40+ log rows), quick quote, model and all 12 calibration segments matched the reference model.
