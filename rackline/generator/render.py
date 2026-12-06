from contextlib import closing
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image
from reportlab import __file__ as reportlab_file
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

DPI = 200
PAGE_W, PAGE_H = letter
INK = colors.HexColor("#222a2e")
FADED = colors.HexColor("#6d787b")
GRID = colors.HexColor("#a9b0b1")
STAMP = colors.Color(.62, .12, .12, alpha=.45)
SCRIPT_FONT = "RacklineScript"
TEMPLATES = (
    {"body_y": 644, "table_y": 499, "order": (0, 1, 2, 3, 4), "kind": "RACK DELIVERY RECORD"},
    {"body_y": 610, "table_y": 447, "order": (2, 3, 0, 4, 1), "kind": "TERMINAL LOAD TICKET"},
    {"body_y": 669, "table_y": 528, "order": (1, 4, 3, 2, 0), "kind": "MOTOR FUEL SHIPPING PAPER"},
)


def script_font():
    if SCRIPT_FONT not in pdfmetrics.getRegisteredFontNames():
        folder = Path(reportlab_file).parent / "fonts"
        face = pdfmetrics.EmbeddedType1Face(str(folder / "callig15.afm"), str(folder / "callig15.pfb"))
        pdfmetrics.registerTypeFace(face)
        pdfmetrics.registerFont(pdfmetrics.Font(SCRIPT_FONT, face.name, "WinAnsiEncoding"))
    return SCRIPT_FONT


def text(pdf, x, y, value, size=10, font="Helvetica", color=INK):
    pdf.setFillColor(color)
    pdf.setFont(font, size)
    pdf.drawString(x, y, str(value))


def heading(pdf, fields, terminal, spec, style):
    pdf.setStrokeColor(INK)
    pdf.setLineWidth(1.5)
    if style == 1:
        pdf.rect(38, 652, 536, 100)
        text(pdf, 53, 725, spec["kind"], 10, "Courier-Bold")
        text(pdf, 53, 702, "BILL OF LADING", 20, "Courier-Bold")
        text(pdf, 53, 678, f'{fields["terminal_name"]}  |  {terminal["city"]}, {terminal["state"]}', 10)
        text(pdf, 53, 663, terminal["address"], 9)
    else:
        text(pdf, 40, 748, fields["terminal_name"].upper(), 15, "Helvetica-Bold")
        text(pdf, 40, 730, f'{terminal["address"]}, {terminal["city"]}, {terminal["state"]}', 9)
        text(pdf, 40, 704, "BILL OF LADING", 20, "Helvetica-Bold")
        text(pdf, 354, 704, spec["kind"], 9, "Courier-Bold")
        pdf.line(38, 690, 574, 690)


def load_fields(pdf, fields, spec, style):
    items = (
        ("BOL NUMBER", fields["bol_number"]),
        ("LOAD DATE / LOCAL TIME", fields["load_date"].replace("T", "  ")[:17]),
        ("CARRIER / SCAC", f'{fields["carrier_name"]}  /  {fields["scac"]}'),
        ("DRIVER", fields["driver_name"]),
        ("TRUCK NUMBER", fields["truck_number"]),
    )
    for i, index in enumerate(spec["order"]):
        x = 42 + (i % 2) * 272 if style != 2 else 42 + (i % 3) * 181
        y = spec["body_y"] - (i // (3 if style == 2 else 2)) * 41
        label, value = items[index]
        text(pdf, x, y, label, 8, "Courier-Bold", FADED)
        text(pdf, x, y - 18, value, 11 if index != 2 or style != 2 else 8, "Helvetica-Bold")


def product_table(pdf, fields, spec, corrected, original):
    y = spec["table_y"]
    columns = (38, 230, 323, 416, 502, 574)
    pdf.setStrokeColor(GRID)
    pdf.setLineWidth(.6)
    pdf.setFillColor(colors.HexColor("#ecedef"))
    pdf.rect(38, y, 536, 24, fill=1, stroke=0)
    pdf.rect(38, y - 44, 536, 68)
    pdf.line(38, y, 574, y)
    headings = ("PRODUCT DESCRIPTION", "GROSS GAL", "NET GAL @ 60 F", "TEMP F", "API GRAV.")
    values = (fields["product_description"], f'{Decimal(fields["gross_gallons"]):,.2f}',
              f'{original:,.2f}', fields["temperature_f"], fields["api_gravity"])
    for i, (label, value) in enumerate(zip(headings, values, strict=True)):
        x = columns[i]
        if i:
            pdf.line(x, y - 44, x, y + 24)
        text(pdf, x + 7, y + 8, label, 8, "Helvetica-Bold")
        text(pdf, x + 7, y - 20, value, 10, "Helvetica" if i == 0 else "Courier-Bold")
    if corrected:
        pdf.setStrokeColor(colors.HexColor("#27365b"))
        pdf.setLineWidth(1)
        pdf.line(328, y - 18, 391, y - 14)
        pdf.line(331, y - 21, 387, y - 17)
        pdf.saveState()
        pdf.translate(332, y - 36)
        pdf.rotate(-5)
        text(pdf, 0, 0, f'{Decimal(fields["net_gallons"]):,.2f}', 15, script_font(),
             colors.HexColor("#24365d"))
        pdf.restoreState()


def footer(pdf, fields, spec):
    y = spec["table_y"] - 76
    text(pdf, 41, y, "LOADING RECORD  /  TERMINAL COPY", 9, "Courier-Bold", FADED)
    text(pdf, 41, y - 19, "Net gallons are temperature corrected at 60 F. Retain this ticket with freight records.", 9)
    text(pdf, 41, y - 38, "Carrier acknowledges receipt of the described product in apparent good order.", 9)
    pdf.setStrokeColor(GRID)
    pdf.line(41, y - 102, 264, y - 102)
    pdf.line(321, y - 102, 570, y - 102)
    text(pdf, 43, y - 97, fields["driver_name"], 18, script_font(), colors.HexColor("#263752"))
    text(pdf, 323, y - 97, "R. Ellis", 18, script_font(), colors.HexColor("#263752"))
    text(pdf, 41, y - 116, "DRIVER SIGNATURE", 8, "Courier-Bold")
    text(pdf, 321, y - 116, "TERMINAL OPERATOR", 8, "Courier-Bold")
    pdf.line(38, 69, 574, 69)
    text(pdf, 41, 52, f'BOL {fields["bol_number"]}     |     TERMINAL RECORD     |     PAGE 1 OF 1', 8, "Courier")


def stamp(pdf, table_y, obstructs):
    pdf.saveState()
    pdf.translate(310 if obstructs else 386, table_y - 30 if obstructs else table_y - 220)
    pdf.rotate(13)
    pdf.setStrokeColor(STAMP)
    pdf.setLineWidth(2)
    pdf.roundRect(0, 0, 121, 30, 3)
    text(pdf, 9, 8, "RECEIVED", 21, "Helvetica-Bold", STAMP)
    pdf.restoreState()


def degrade(image, rng, angle):
    image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor="white")
    pixels = np.asarray(image, dtype=np.float32).copy()
    y = int(rng.integers(330, 1480))
    pixels[y:y + 21] = 24 + pixels[y:y + 21] * .87
    pixels += rng.normal(-5, 9, pixels.shape).astype(np.float32)
    return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))


def render(path, fields, terminal, *, style, corrected, original, degraded, obstructs, angle, rng):
    pdf_bytes = BytesIO()
    pdf = canvas.Canvas(pdf_bytes, pagesize=letter, invariant=1)
    spec = TEMPLATES[style]
    heading(pdf, fields, terminal, spec, style)
    load_fields(pdf, fields, spec, style)
    product_table(pdf, fields, spec, corrected, original)
    footer(pdf, fields, spec)
    if degraded:
        stamp(pdf, spec["table_y"], obstructs)
    pdf.save()
    with pdfium.PdfDocument(pdf_bytes.getvalue()) as document:
        with closing(document[0]) as page, closing(page.render(scale=DPI / 72)) as bitmap:
            image = bitmap.to_pil().convert("RGB")
    if degraded:
        image = degrade(image, rng, angle)
    image.save(path, dpi=(DPI, DPI), compress_level=4)
