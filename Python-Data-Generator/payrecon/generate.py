"""Generate the first-slice files. Run: python -m payrecon.generate

The whole timeline is built from start_date, then cut at as_of_date, so moving
as_of_date forward reveals new events without rewriting earlier sales.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import random
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from . import __version__
from .rules import DOUALA, UTC_FORMAT, business_date, customer_fee, provider_settlement, validate_config

COLUMNS = {
    "customers": "customer_id first_name last_name email phone customer_type registered_at_utc customer_status",
    "products": "product_id sku product_name category brand description unit_selling_price cost_price product_status",
    "provider_config": "merchant_id provider_id channel currency settlement_delay_days customer_fee_rate "
                       "customer_fee_settlement_treatment",
    "sales_orders": "order_id invoice_number customer_id merchant_id order_timestamp_utc currency "
                    "subtotal_amount discount_total_amount amount_due order_status",
    "sales_order_items": "order_item_id order_id product_id sku_snapshot description_snapshot quantity "
                         "unit_selling_price discount_amount line_total",
    "sales_ledger": "sale_id merchant_id order_id merchant_reference provider_id channel currency sale_amount "
                    "customer_fee_amount customer_total_amount sale_timestamp_utc source_status payment_status",
    "payment_transactions": "payment_id sale_id merchant_reference provider_id channel currency sale_amount "
                            "customer_fee_amount customer_total_amount initiated_at_utc completed_at_utc "
                            "source_status payment_status provider_txn_id",
    "provider_transactions": "provider_txn_id merchant_reference merchant_id provider_id currency "
                             "transaction_amount amount_basis provider_fee_amount provider_settlement_amount "
                             "txn_timestamp_utc provider_status settlement_batch_id source_system",
    "settlement_batches": "settlement_batch_id provider_id merchant_id currency batch_date settlement_date "
                          "transaction_count total_transaction_amount total_provider_fee_amount "
                          "total_provider_settlement_amount batch_status source_system",
    "bank_transactions": "bank_txn_id bank_reference settlement_batch_id currency bank_received_amount "
                         "transaction_date value_date description source_system",
}
COLUMNS = {name: text.split() for name, text in COLUMNS.items()}
SQL_TABLES = list(COLUMNS)[:7]  # in foreign-key order

# scenario -> (days after start_date, sale amounts, settles, description)
SCENARIOS = {
    "S01": (4, [10000], True, "Normal payment and batch"),
    "S02": (5, [10001], True, "Fractional customer fee, sale just after local midnight"),
    "S03": (6, [15000], False, "No settlement after the due date"),
    "S04": (7, [5000], True, "Normal payment and batch"),
    "S05": (8, [20000, 30000, 50000], True, "Bank credit 100 XAF short of the batch total"),
    "S06": (11, [1000, 2000, 3000], True, "Several transactions in one batch"),
    "S07": (19, [8000], True, "Not yet due on 2026-01-20"),
}
SHORTFALLS = {"BAT-S05": 100}  # fictional injected anomaly, XAF
PRODUCTS = [("smartphones", "Phone", 85000), ("laptops", "Laptop", 250000), ("tablets", "Tablet", 120000),
            ("accessories", "USB-C Cable", 3000), ("storage devices", "Flash Drive 64GB", 6000),
            ("networking equipment", "Wi-Fi Router", 25000)]
FIRST = ["Alix", "Brice", "Carine", "Didier", "Estelle", "Franck", "Grace", "Hermann"]
LAST = ["Testa", "Sample", "Demo", "Mockson", "Fictif"]


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime(UTC_FORMAT)


def build(config: dict) -> dict:
    validate_config(config)
    start, as_of = date.fromisoformat(config["start_date"]), date.fromisoformat(config["as_of_date"])
    delay, rate = config["settlement_delay_days"], Decimal(config["customer_fee_rate"])
    merchant, provider, currency = config["merchant_id"], config["provider_id"], config["currency"]
    rng = random.Random(config["seed"])
    data = {name: [] for name in COLUMNS}
    created = utc_text(datetime.combine(start, time(0), DOUALA))

    for n in range(1, 21):
        guest = n % 4 == 0
        data["customers"].append(dict(
            customer_id=f"CUS-{n:03d}", first_name=rng.choice(FIRST), last_name=rng.choice(LAST),
            email=f"customer{n:03d}@example.test", phone=f"SYNTH-PHONE-{n:03d}",
            customer_type="guest" if guest else "registered",
            registered_at_utc="" if guest else created, customer_status="active"))
    for n, (category, name, price) in enumerate(PRODUCTS, start=1):
        data["products"].append(dict(
            product_id=f"PRD-{n:03d}", sku=f"SKU-{n:03d}", product_name=name, category=category,
            brand="DemoBrand", description=f"Synthetic {name}", unit_selling_price=price,
            cost_price=price * 7 // 10, product_status="active"))
    data["provider_config"].append(dict(
        merchant_id=merchant, provider_id=provider, channel=config["channel"], currency=currency,
        settlement_delay_days=delay, customer_fee_rate=config["customer_fee_rate"],
        customer_fee_settlement_treatment="PAYS_PROVIDER_FEE"))

    plan = []  # (sale key, business day, local time, order lines, batch id or None)
    for scenario, (offset, amounts, settles, _) in SCENARIOS.items():
        for n, amount in enumerate(amounts, start=1):
            product = data["products"][4]
            quantity = math.ceil(amount / product["unit_selling_price"])
            lines = [(product, quantity, quantity * product["unit_selling_price"] - amount)]
            clock = time(0, 30) if scenario == "S02" else time(10, n)
            plan.append((f"{scenario}-{n}", start + timedelta(days=offset), clock, lines,
                         f"BAT-{scenario}" if settles else None))
    for n in range(1, config["total_sales"] - len(plan) + 1):
        day = start + timedelta(days=rng.randrange(config["generation_days"]))
        lines = [(p, rng.randint(1, 2), rng.choice([0, 0, 0, 500]))
                 for p in rng.sample(data["products"], rng.randint(1, 3))]
        plan.append((f"BG-{n:04d}", day, time(rng.randint(8, 17), rng.randrange(60)), lines, f"BAT-{day:%Y%m%d}"))

    batches = {}
    for key, day, clock, lines, batch_id in plan:
        customer = rng.choice(data["customers"])["customer_id"]
        if day > as_of:
            continue  # not happened yet; the random draws above stay the same
        moment = datetime.combine(day, clock, DOUALA)
        ordered, paid = utc_text(moment), utc_text(moment + timedelta(minutes=2))
        order_id, sale_id, reference = f"ORD-{key}", f"SAL-{key}", f"MREF-{key}"
        subtotal = discount = 0
        for n, (product, quantity, off) in enumerate(lines, start=1):
            price = product["unit_selling_price"]
            subtotal += quantity * price
            discount += off
            data["sales_order_items"].append(dict(
                order_item_id=f"ITM-{key}-{n}", order_id=order_id, product_id=product["product_id"],
                sku_snapshot=product["sku"], description_snapshot=product["product_name"], quantity=quantity,
                unit_selling_price=price, discount_amount=off, line_total=quantity * price - off))
        amount = subtotal - discount
        fee = int(customer_fee(amount, rate))
        data["sales_orders"].append(dict(
            order_id=order_id, invoice_number=f"INV-{key}", customer_id=customer, merchant_id=merchant,
            order_timestamp_utc=ordered, currency=currency, subtotal_amount=subtotal,
            discount_total_amount=discount, amount_due=amount, order_status="completed"))
        money = dict(sale_id=sale_id, merchant_reference=reference, provider_id=provider,
                     channel=config["channel"], currency=currency, sale_amount=amount,
                     customer_fee_amount=fee, customer_total_amount=amount + fee)
        data["sales_ledger"].append(dict(
            money, merchant_id=merchant, order_id=order_id, sale_timestamp_utc=paid,
            source_status="PAID", payment_status="successful"))
        data["payment_transactions"].append(dict(
            money, payment_id=f"PAY-{key}", initiated_at_utc=ordered, completed_at_utc=paid,
            source_status="SUCCESSFUL", payment_status="successful", provider_txn_id=f"PTX-{key}"))
        settled_on = day + timedelta(days=delay)
        visible_batch = batch_id if batch_id and settled_on <= as_of else ""
        data["provider_transactions"].append(dict(
            provider_txn_id=f"PTX-{key}", merchant_reference=reference, merchant_id=merchant,
            provider_id=provider, currency=currency, transaction_amount=amount + fee,
            amount_basis="CUSTOMER_TOTAL", provider_fee_amount=fee,
            provider_settlement_amount=provider_settlement(amount + fee, fee),
            txn_timestamp_utc=paid, provider_status="SUCCESSFUL", settlement_batch_id=visible_batch,
            source_system="SIM_PROVIDER"))
        if visible_batch:
            batches.setdefault(batch_id, {"day": day, "settled": settled_on, "amounts": []})
            batches[batch_id]["amounts"].append((amount + fee, fee, amount))

    for batch_id, batch in sorted(batches.items()):
        gross, fees, net = (sum(column) for column in zip(*batch["amounts"]))
        data["settlement_batches"].append(dict(
            settlement_batch_id=batch_id, provider_id=provider, merchant_id=merchant, currency=currency,
            batch_date=batch["day"].isoformat(), settlement_date=batch["settled"].isoformat(),
            transaction_count=len(batch["amounts"]), total_transaction_amount=gross,
            total_provider_fee_amount=fees, total_provider_settlement_amount=net,
            batch_status="SENT", source_system="SIM_PROVIDER"))
        data["bank_transactions"].append(dict(
            bank_txn_id=f"BNK-{batch_id}", bank_reference=f"PAYOUT-{batch_id}", settlement_batch_id=batch_id,
            currency=currency, bank_received_amount=net - SHORTFALLS.get(batch_id, 0),
            transaction_date=batch["settled"].isoformat(), value_date=batch["settled"].isoformat(),
            description="Synthetic mobile money payout", source_system="SIM_BANK"))
    return data


def csv_text(columns: list, rows: list) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def generate(config: dict, root: Path) -> Path:
    """Write to <root>/<as_of_date>/. Never replace a file whose content differs."""
    data = build(config)
    out = root / config["as_of_date"]
    files = {f"{'seed' if n in SQL_TABLES else 'fabric'}/{n}.csv": csv_text(COLUMNS[n], data[n]) for n in COLUMNS}
    files["replay/provider_transactions_redelivery.csv"] = files["fabric/provider_transactions.csv"]
    catalogue = [{"scenario_id": k, "description": v[3]} for k, v in SCENARIOS.items()]
    files["test/scenario_catalogue.csv"] = csv_text(["scenario_id", "description"], catalogue)
    for name, text in files.items():
        path = out / name
        if path.exists() and path.read_bytes() != text.encode("utf-8"):
            raise FileExistsError(f"{path} exists with different content; use another --out folder")
    for name, text in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(text.encode("utf-8"))
    metadata = {"generator_version": __version__,
                "run_timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "config": config,
                "files": {n: hashlib.sha256(t.encode("utf-8")).hexdigest() for n, t in files.items()}}
    (out / "generation_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/slice.json")
    parser.add_argument("--out", default="out")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    print(f"Synthetic files written to {generate(config, Path(args.out))}")


if __name__ == "__main__":
    main()
