"""Build the files buyers download into site/dist/_products/<sku>/<version>/ plus manifest.json.

The Worker refuses public requests under /_products/; files leave only through /download/<token>/...
Test mode (default) produces TEST BUILD files with placeholder rates. --release refuses null rates.

    python -m scripts.package_products [--release] [--out site/dist/_products]
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from engine.spec import TRADES, load_trade
from workbook.build import build

ROOT = Path(__file__).resolve().parents[1]
TITLE = {"pressure_washing": "Pressure-Washing", "house_cleaning": "House-Cleaning", "window_cleaning": "Window-Cleaning"}


def package(out: Path, mode: str) -> dict:
    manifest: dict[str, dict[str, list[str]]] = {}
    if out.exists():
        shutil.rmtree(out)
    with tempfile.TemporaryDirectory() as tmp:
        for trade in TRADES:
            version = load_trade(trade, mode).version
            for edition in ("core", "pro"):
                sku = f"{trade.replace('_', '-')}-{edition}"
                dest = out / sku / version
                dest.mkdir(parents=True)
                base = f"Suds-and-Sums-{TITLE[trade]}-{edition.capitalize()}-v{version}"
                files = {
                    f"{base}-Excel.xlsx": build(trade, edition, Path(tmp), mode, True, "excel")[0],
                    f"{base}-Google-Sheets.xlsx": build(trade, edition, Path(tmp), mode, True, "sheets")[0],
                }
                for name, src in files.items():
                    shutil.copyfile(src, dest / name)
                manifest[sku] = {version: sorted(files)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "site" / "dist" / "_products"))
    a = ap.parse_args()
    m = package(Path(a.out), "release" if a.release else "test")
    print(json.dumps(m, indent=1))


if __name__ == "__main__":
    main()
