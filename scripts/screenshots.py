"""Render real workbook screenshots for the product pages (site/public/img).

Each shot = the real generated workbook, filled with sample inputs, with every other sheet hidden,
printed to PDF by LibreOffice and cropped. Regenerate after any workbook change or at release.
"""
from __future__ import annotations

import json
import random
import subprocess
import tempfile
from pathlib import Path

import openpyxl
from pdf2image import convert_from_path
from openpyxl.worksheet.print_settings import PrintArea
from PIL import Image, ImageChops

from engine.spec import ROOT, load_trade
from workbook.build import build

OUT = ROOT / "site" / "public" / "img"
SLUG = {"pressure_washing": "pressure-washing", "house_cleaning": "house-cleaning", "window_cleaning": "window-cleaning"}
SAMPLE = {  # quick-quote sample per trade: job, units, {modifier: option}
    "pressure_washing": ("house_soft_wash", 2400, {"condition": "heavy", "stories": "two"}),
    "house_cleaning": ("deep_clean", 2200, {"condition": "average", "pets": "some"}),
    "window_cleaning": ("standard_pane", 34, {"sides": "both", "stories": "two"}),
}


def crop(img: Image.Image, pad=24) -> Image.Image:
    bg = Image.new(img.mode, img.size, (255, 255, 255))
    box = ImageChops.difference(img, bg).getbbox()
    if not box:
        return img
    l, t, r, b = box
    return img.crop((max(l - pad, 0), max(t - pad, 0), min(r + pad, img.width), min(b + pad, img.height)))


def shot(xlsx: Path, sheet: str, dest: Path, tmp: Path):
    wb = openpyxl.load_workbook(xlsx)
    for ws in wb.worksheets:
        ws.sheet_state = "visible" if ws.title == sheet else "hidden"
        if ws.title != sheet:
            ws._print_area = PrintArea()   # LibreOffice prints hidden sheets that have a print area
    wb.active = wb.sheetnames.index(sheet)
    one = tmp / f"{dest.stem}.xlsx"
    wb.save(one)
    subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "pdf", "--outdir", str(tmp), str(one)],
                   check=True, capture_output=True, timeout=300)
    page = convert_from_path(str(tmp / f"{dest.stem}.pdf"), dpi=110, first_page=1, last_page=1)[0].convert("RGB")
    img = crop(page)
    dest = dest.with_suffix(".webp")
    img.save(dest, "WEBP", quality=82, method=4)
    print(dest, img.size)


def fill_quick(xlsx: Path, layout: dict, trade: str):
    t = load_trade(trade)
    job, units, mods = SAMPLE[trade]
    wb = openpyxl.load_workbook(xlsx)
    ws, L = wb["Quote at the curb"], layout["quick"]
    ws[L["job"]] = t.job(job).label
    ws[L["units"]] = units
    for m, o in mods.items():
        if m in L:
            ws[L[m]] = next(x.label for x in t.modifier(m).options if x.id == o)
    ws[L["crew"]], ws[L["travel_min"]] = 2, 30
    if "log" in layout:  # Pro: a realistic job log so Calibration shows real numbers
        rng = random.Random(7)
        cols, row = layout["log"]["cols"], layout["log"]["first_row"]
        for j in t.job_types[:3]:
            for _ in range(rng.choice([4, 7, 11])):
                crew = rng.choice([1, 2, 2])
                u = round(rng.uniform(0.5, 2.0) * j.rate * 2, 0)
                productive = u / (j.rate * rng.uniform(0.8, 1.05)) / crew * 60
                log = wb["Job Log"]
                log[f"{cols['job']}{row}"] = j.label
                log[f"{cols['units']}{row}"] = u
                log[f"{cols['crew']}{row}"] = crew
                log[f"{cols['onsite']}{row}"] = round(productive + j.setup_minutes)
                log[f"{cols['source']}{row}"] = rng.choice(["Live", "Live", "Past"])
                row += 1
    wb.save(xlsx)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        for trade, slug in SLUG.items():
            for ed in ("core", "pro"):
                x, lay = build(trade, ed, tmp / "b", protect=False)
                layout = json.loads(lay.read_text())
                fill_quick(x, layout, trade)
                shot(x, "Quote at the curb", OUT / f"{slug}-{ed}-quote.png", tmp)
                if ed == "pro":
                    shot(x, "Calibration", OUT / f"{slug}-pro-calibration.png", tmp)


if __name__ == "__main__":
    main()
