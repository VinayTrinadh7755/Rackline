import csv
import hashlib
import json
import math
import wave
from decimal import Decimal as D
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from rackline.generator.render import render
from rackline.rules.correction import fuel_family, volume_correction_factor

CENTS = D("0.01")
BILLING_GROUPS = (
    ("BR", ("REG", "REG", "REG", "REG", "REG")),
    ("DEL", ("ULSD", "RD", "ULSD", "RD", "ULSD")),
    ("BR", ("PREM", "REG", "REG", "PREM", "REG")),
    ("CAL", ("ULSD", "B20", "ULSD", "B20", "ULSD")),
    ("SUN", ("RD",) * 5),
    ("PRA", ("PREM", "B20", "PREM", "B20", "B20")),
)
STAMPED_GALLONS = {0, 1, 2, 7, 12, 15}
HANDWRITTEN = {0, 6, 7, 12, 16}
FIELDS = (
    "invoice_number", "carrier_code", "period_start", "period_end", "bol_number",
    "claimed_gallons", "claimed_rate", "claimed_amount",
)


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(line for line in stream if not line.startswith("#")))


def write_rows(path, entries, columns=FIELDS):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(entries)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tank_facts(index, slot, seed, rng, terminal, carrier, product):
    day = (5 + index % 8) if index >= 25 else 16 + index % 3
    day = {0: 16, 8: 17, 15: 25, 17: 20, 19: 20}.get(index, day)
    temp = D(int(rng.integers(63, 95)))
    temp = {8: D(44), 16: D(60), 18: D(94)}.get(index, temp)
    gross = D(int(rng.integers(765000, 860000))).scaleb(-2)
    net = (gross * volume_correction_factor(temp, fuel_family(product["code"]))).quantize(CENTS)
    driver = ("Mike Torres", "Elena Doyle", "Caleb James", "Rosa King", "Drew Garcia")[slot]
    return {
        "bol_number": str(8847321 + index + (seed - 42) * 100),
        "load_date": f"2026-11-{day:02d}T{6 + slot * 2:02d}:{index * 7 % 60:02d}:00",
        "terminal_name": terminal["name"], "carrier_name": carrier["name"], "scac": carrier["scac"],
        "driver_name": driver, "truck_number": str(4412 + index * 3), "product_description": product["name"],
        "gross_gallons": str(gross), "net_gallons": str(net), "temperature_f": str(temp),
        "api_gravity": "61.2" if fuel_family(product["code"]) == "GASOLINE" else "33.8",
    }


def invoice_line(invoice, carrier, fields, product, contracts, index):
    date_key = fields["load_date"][:10]
    candidates = [row for row in contracts if row["carrier_code"] == carrier and row["product_code"] == product]
    window = next((row for row in reversed(candidates) if row["valid_from"] <= date_key
                   and (not row["valid_to"] or date_key <= row["valid_to"])), candidates[-1])
    net = D(fields["net_gallons"])
    rate = D(candidates[0]["rate_per_gallon"] if index in {3, 4} else window["rate_per_gallon"])
    gallons = net
    if index in {0, 1, 2, 6, 11}:
        allowed = net * D(window["tolerance_pct"])
        cents = math.floor(allowed * 100)
        gallons += D(cents + (1 if index < 3 else 0)).scaleb(-2)
    amount = round(gallons * rate, 2)
    if index in {5, 10}:
        amount += D("49.99")
    return dict(zip(FIELDS, (invoice, carrier, "2026-11-01", "2026-11-30", fields["bol_number"],
                             str(gallons), str(rate), str(amount)), strict=True))


def voice_notes(folder, docs):
    scripts = (
        (0, "SHORT_DELIVERY", "200", "This is Mike, truck 4412. The rack shorted me about two hundred gallons"),
        (7, "PAPERWORK_CORRECTION", None, "Delta dispatch here. The terminal corrected the net gallons by hand"),
        (18, "TEMPERATURE_CHECK", None, "Calling from Calumet. Please verify the temperature on the load ticket"),
    )
    notes = []
    for sequence, (index, intent, gallons, message) in enumerate(scripts, start=1):
        bol = docs[index]["fields"]["bol_number"]
        transcript = f"{message} on BOL {bol}."
        stem = f"driver-{sequence}"
        (folder / f"{stem}.txt").write_bytes((transcript + "\n").encode())
        notes.append({"stem": stem, "transcript": transcript, "bol_number": bol,
                      "gallons_mentioned": gallons, "intent": intent})
    if find_spec("pyttsx3") is not None:
        synthesize(folder, notes)
    return notes


def synthesize(folder, notes):
    import pyttsx3

    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", 155)
        with TemporaryDirectory() as directory:
            for note in notes:
                audio = Path(directory) / f'{note["stem"]}.wav'
                engine.save_to_file(note["transcript"], str(audio))
                engine.runAndWait()
                with wave.open(str(audio), "rb") as source:
                    with wave.open(str(folder / audio.name), "wb") as output:
                        output.setparams(source.getparams())
                        output.writeframes(source.readframes(source.getnframes()))
    except (ImportError, RuntimeError, OSError, wave.Error):
        return  # Text scripts remain usable when no local speech engine is available.


def build(root, seed=42, *, write_manifest=True):
    fixtures = root / "fixtures"
    generated = root / "generated"
    for subfolder in ("bols", "invoices", "voice"):
        (generated / subfolder).mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    terminals = rows(fixtures / "terminals.csv")
    carriers = {row["code"]: row for row in rows(fixtures / "carriers.csv")}
    products = {row["code"]: row for row in rows(fixtures / "products.csv")}
    contracts = rows(fixtures / "contracts.csv")
    invoice_truth, docs, defects, inside, clean = {}, [], [], [], []
    rule_by_index = {0: "R002", 1: "R002", 2: "R002", 3: "R003", 4: "R003",
                     5: "R004", 10: "R004", 15: "R006"}
    disposition = {"APPROVED": 19, "APPROVED_WITH_NOTES": 1, "NEEDS_VERIFICATION": 1, "EXCEPTION": 11}
    for group, (carrier_code, product_codes) in enumerate(BILLING_GROUPS, start=1):
        invoice = f"INV-2026-{group:04}"
        entries = []
        for slot, product_code in enumerate(product_codes):
            index = (group - 1) * 5 + slot
            terminal = terminals[index % len(terminals)]
            fields = tank_facts(index, slot, seed, rng, terminal, carriers[carrier_code], products[product_code])
            corrected = index in HANDWRITTEN
            angle = round(float(rng.uniform(.5, 2.5)), 3) * (1 if index % 2 == 0 else -1) if index < 20 else 0
            filename = f'{fields["bol_number"]}.png'
            path = generated / "bols" / filename
            original = D(fields["net_gallons"]) + (D("91.23") if corrected else 0)
            render(path, fields, terminal, style=index % 3, corrected=corrected, original=original,
                   degraded=index < 20, obstructs=index in STAMPED_GALLONS, angle=angle,
                   rng=np.random.default_rng([seed, index]))
            docs.append({"filename": filename, "sha256": digest(path), "fields": fields,
                         "was_corrected": ["net_gallons"] if corrected else [], "skew": angle,
                         "template": index % 3, "stamp_over_net": index in STAMPED_GALLONS})
            entries.append(invoice_line(invoice, carrier_code, fields, product_code, contracts, index))
            identity = {"invoice_number": invoice, "bol_number": fields["bol_number"]}
            if index in rule_by_index:
                defects.append(identity | {"rule_code": rule_by_index[index]})
            if index in {6, 11}:
                inside.append(identity)
        if group == 3:
            first = docs[0]["fields"]
            repeated = invoice_line(invoice, carrier_code, first, "REG", contracts, -1)
            entries.extend([repeated, repeated | {"bol_number": "9999999"}])
            defects.extend({"invoice_number": invoice, "bol_number": row["bol_number"], "rule_code": rule}
                           for row, rule in zip(entries[-2:], ("R005", "R001"), strict=True))
        if group in {5, 6}:
            clean.append(invoice)
        invoice_truth[invoice] = len(entries)
        write_rows(generated / "invoices" / f"{invoice}.csv", entries)
    truth = {"seed": seed, "bols": docs, "invoices": invoice_truth, "defects": defects,
             "in_tolerance": inside, "clean_invoices": clean, "dispositions": disposition,
             "review_examples": {
                 "warning": docs[8]["fields"]["bol_number"], "low_confidence": docs[7]["fields"]["bol_number"],
                 "misread_net": docs[12]["fields"]["bol_number"],
             }, "voicemails": voice_notes(generated / "voice", docs)}
    if write_manifest:
        (fixtures / "ground_truth.json").write_bytes((json.dumps(truth, indent=2) + "\n").encode())
    return truth
