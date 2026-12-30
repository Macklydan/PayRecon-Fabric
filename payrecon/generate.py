"""Generate the first-slice synthetic files. Standard library only.

Run from the project root:  python -m payrecon.generate
Scenario records are fixed; the seed only changes the background sales.
"""
import argparse
import csv
import hashlib
import json
import random
import shutil
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from . import __version__

# Africa/Douala is UTC+1 all year, so a fixed offset is enough (no tzdata needed).
DOUALA = timezone(timedelta(hours=1))
SHORTFALL_XAF = 100
FILLER_FIRST_AGE, FILLER_LAST_AGE = 20, 7  # days before as_of_date

# scenario -> (age in days, amounts, batch id or None, bank shortfall, description)
SCENARIOS = {
    "S01": (8, [10000], "BAT-S01", 0, "Exact match through the whole chain"),
    "S02": (8, [25000], "BAT-S02", 0, "Correct payout net of the fee"),
    "S03": (14, [15000], None, 0, "Missing settlement, past the window"),
    "S04": (8, [5000], "BAT-S04", 0, "Provider file delivered twice"),
    "S05": (8, [20000, 30000, 50000], "BAT-S05", SHORTFALL_XAF, "Short batch payout"),
    "S06": (8, [1000, 2000, 3000], "BAT-S06", 0, "Several transactions, one bank credit"),
    "S07": (0, [8000], None, 0, "Settlement not yet due"),
}


def fee_for(gross: int, rate: Decimal) -> int:
    """Fee in whole XAF. No rounding rule is approved, so never round."""
    fee = Decimal(gross) * rate
    if fee != fee.to_integral_value():
        raise ValueError(f"Fee {fee} on {gross} XAF needs a rounding rule, which is not approved")
    return int(fee)


def utc_stamp(day: date, seconds_after_nine: int) -> str:
    local = datetime.combine(day, time(9), DOUALA) + timedelta(seconds=seconds_after_nine)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_csv(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def build(config: dict) -> dict:
    rate = Decimal(config["fee_rate"])
    delay = int(config["settlement_delay_days"])
    as_of = date.fromisoformat(config["as_of_date"])
    if not 1 <= delay <= FILLER_LAST_AGE:
        raise ValueError(f"settlement_delay_days must be 1..{FILLER_LAST_AGE} for these scenarios")
    scenario_count = sum(len(s[1]) for s in SCENARIOS.values())
    if config["total_sales"] < scenario_count:
        raise ValueError(f"total_sales must be at least {scenario_count}")

    rng = random.Random(config["seed"])
    sales, txns, batches, catalogue = [], [], {}, []

    def add_sale(key, day, gross, batch_id, offset):
        sale_id, txn_id, ref = f"SAL-{key}", f"PTX-{key}", f"ORD-{key}"
        fee = fee_for(gross, rate)
        common = {"merchant_reference": ref, "currency": config["currency"]}
        sales.append({"sale_id": sale_id, "merchant_id": config["merchant_id"],
                      "provider_id": config["provider_id"], **common,
                      "sale_timestamp_utc": utc_stamp(day, offset),
                      "gross_amount": gross, "payment_status": "successful"})
        txns.append({"provider_txn_id": txn_id, "provider_id": config["provider_id"], **common,
                     "txn_timestamp_utc": utc_stamp(day, offset + 30),
                     "gross_amount": gross, "fee_amount": fee, "net_amount": gross - fee,
                     "source_status": "SUCCESSFUL", "settlement_batch_id": batch_id or ""})
        if batch_id:
            batch = batches.setdefault(batch_id, {"date": day + timedelta(days=delay), "txns": [], "short": 0})
            batch["txns"].append(txns[-1])
        return sale_id

    for scenario_id, (age, amounts, batch_id, short, text) in SCENARIOS.items():
        ids = [add_sale(f"{scenario_id}-{n}", as_of - timedelta(days=age), amount, batch_id, n * 60)
               for n, amount in enumerate(amounts, start=1)]
        if batch_id:
            batches[batch_id]["short"] = short
        catalogue.append({"scenario_id": scenario_id, "description": text,
                          "sale_ids": ";".join(ids), "settlement_batch_id": batch_id or ""})

    for n in range(1, config["total_sales"] - scenario_count + 1):
        day = as_of - timedelta(days=rng.randint(FILLER_LAST_AGE, FILLER_FIRST_AGE))
        # Multiples of 100 XAF keep a 2% fee exact.
        add_sale(f"BG-{n:04d}", day, rng.randint(5, 500) * 100, f"BAT-{day:%Y%m%d}", rng.randrange(0, 28800))

    batch_rows, bank_rows = [], []
    for batch_id, batch in sorted(batches.items()):
        total = {k: sum(t[f"{k}_amount"] for t in batch["txns"]) for k in ("gross", "fee", "net")}
        reference = f"PAYOUT-{batch_id}"
        batch_rows.append({"settlement_batch_id": batch_id, "provider_id": config["provider_id"],
                           "batch_date": batch["date"].isoformat(), "currency": config["currency"],
                           "transaction_count": len(batch["txns"]), "total_gross": total["gross"],
                           "total_fee": total["fee"], "total_net": total["net"],
                           "payout_reference": reference})
        bank_rows.append({"bank_txn_id": f"BNK-{batch_id}", "value_date": batch["date"].isoformat(),
                          "currency": config["currency"], "amount": total["net"] - batch["short"],
                          "direction": "CREDIT", "bank_reference": reference,
                          "description": "Synthetic mobile money payout"})

    return {"sales": sales, "txns": txns, "batches": batch_rows, "bank": bank_rows,
            "catalogue": catalogue,
            "config_rows": [{k: config[k] for k in ("merchant_id", "provider_id", "currency",
                                                    "fee_rate", "settlement_delay_days")}]}


def generate(config: dict, out: Path) -> None:
    data = build(config)
    files = {
        "seed/sales_ledger_seed.csv": data["sales"],
        "seed/provider_config_seed.csv": data["config_rows"],
        "fabric/provider_transactions.csv": data["txns"],
        "fabric/settlement_batches.csv": data["batches"],
        "fabric/bank_statement.csv": data["bank"],
        "test/scenario_catalogue.csv": data["catalogue"],
    }
    for name, rows in files.items():
        write_csv(out / name, rows)
    replay = out / "replay" / "provider_transactions_redelivery.csv"
    replay.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(out / "fabric/provider_transactions.csv", replay)
    names = [*files, "replay/provider_transactions_redelivery.csv"]
    metadata = {
        "generator_version": __version__,
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": config,
        "files": {n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in names},
    }
    (out / "generation_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/slice.json")
    parser.add_argument("--out", default="out")
    args = parser.parse_args()
    generate(json.loads(Path(args.config).read_text(encoding="utf-8")), Path(args.out))
    print(f"Synthetic files written to {args.out}")


if __name__ == "__main__":
    main()
