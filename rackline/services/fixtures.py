from datetime import date
from decimal import Decimal

from sqlalchemy import select

from rackline.generator.build import rows
from rackline.models import Carrier, Contract, Product, Terminal


def load_fixtures(db, folder):
    models = {
        "carriers": (Carrier, ("code", "scac", "name")),
        "products": (Product, ("code", "name")),
        "terminals": (Terminal, ("code", "name", "city", "state")),
    }
    by_code = {}
    for file, (model, columns) in models.items():
        entries = {item.code: item for item in db.scalars(select(model))}
        for row in rows(folder / f"{file}.csv"):
            values = {key: row[key] for key in columns}
            if model is Carrier:
                values |= {"active_from": date.fromisoformat(row["active_from"]),
                           "active_to": date.fromisoformat(row["active_to"]) if row["active_to"] else None}
            elif model is Product:
                values |= {"is_renewable": row["is_renewable"] == "true",
                           "ci_gco2e_per_mj": Decimal(row["ci_gco2e_per_mj"])}
            if row["code"] not in entries:
                entries[row["code"]] = model(**values)
                db.add(entries[row["code"]])
        by_code[model] = entries
    db.flush()
    existing = {(row.carrier_id, row.product_id, row.valid_from) for row in db.scalars(select(Contract))}
    for row in rows(folder / "contracts.csv"):
        carrier_id = by_code[Carrier][row["carrier_code"]].id
        product_id = by_code[Product][row["product_code"]].id
        start = date.fromisoformat(row["valid_from"])
        if (carrier_id, product_id, start) not in existing:
            db.add(Contract(carrier_id=carrier_id, product_id=product_id, valid_from=start,
                            valid_to=date.fromisoformat(row["valid_to"]) if row["valid_to"] else None,
                            rate_per_gallon=Decimal(row["rate_per_gallon"]),
                            tolerance_pct=Decimal(row["tolerance_pct"])))
