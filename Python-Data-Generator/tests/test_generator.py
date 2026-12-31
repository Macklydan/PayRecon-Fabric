import csv
import hashlib
import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from payrecon import sqlserver
from payrecon.generate import COLUMNS, SQL_TABLES, build, generate
from payrecon.rules import ceil_xaf, customer_fee, is_overdue, validate_config

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config/slice.json").read_text())
RATE = Decimal("0.01")


def by(rows, key):
    return {r[key]: r for r in rows}


class RuleTests(unittest.TestCase):
    def test_customer_fee_rounds_up(self):
        self.assertEqual(customer_fee(10000, RATE), 100)
        self.assertEqual(customer_fee(10001, RATE), 101)
        self.assertEqual(ceil_xaf(Decimal("100.01")), 101)

    def test_due_date_uses_douala_date(self):
        stamp = "2026-01-05T23:30:00Z"  # 6 January in Douala, so due on the 7th
        self.assertFalse(is_overdue(stamp, 1, date(2026, 1, 7)))
        self.assertTrue(is_overdue(stamp, 1, date(2026, 1, 8)))

    def test_bad_config_is_rejected(self):
        for change in ({"currency": "EUR"}, {"total_sales": 3}, {"customer_fee_rate": 0.01},
                       {"as_of_date": "2025-12-31"}, {"customer_fee_settlement_treatment": "unresolved"}):
            with self.subTest(change), self.assertRaises(ValueError):
                validate_config({**CONFIG, **change})
        with self.assertRaises(ValueError):
            validate_config({k: v for k, v in CONFIG.items() if k != "seed"})


class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = build(CONFIG)

    def test_columns_and_unique_keys(self):
        for table, rows in self.d.items():
            self.assertTrue(rows, table)
            self.assertTrue(all(set(r) == set(COLUMNS[table]) for r in rows), table)
            keys = sqlserver.KEYS.get(table, COLUMNS[table][:1])
            self.assertEqual(len({tuple(r[k] for k in keys) for r in rows}), len(rows), table)
        self.assertEqual(len(self.d["sales_ledger"]), CONFIG["total_sales"])

    def test_foreign_keys(self):
        for child, column, parent, key in (
                ("sales_orders", "customer_id", "customers", "customer_id"),
                ("sales_order_items", "order_id", "sales_orders", "order_id"),
                ("sales_order_items", "product_id", "products", "product_id"),
                ("sales_ledger", "order_id", "sales_orders", "order_id"),
                ("payment_transactions", "sale_id", "sales_ledger", "sale_id"),
                ("bank_transactions", "settlement_batch_id", "settlement_batches", "settlement_batch_id")):
            self.assertLessEqual({r[column] for r in self.d[child]}, {r[key] for r in self.d[parent]}, child)

    def test_order_and_fee_arithmetic(self):
        orders = by(self.d["sales_orders"], "order_id")
        for sale in self.d["sales_ledger"]:
            order = orders[sale["order_id"]]
            lines = [i for i in self.d["sales_order_items"] if i["order_id"] == order["order_id"]]
            for i in lines:
                self.assertEqual(i["line_total"], i["quantity"] * i["unit_selling_price"] - i["discount_amount"])
            self.assertEqual(order["amount_due"], sum(i["line_total"] for i in lines))
            self.assertEqual(sale["sale_amount"], order["amount_due"])
            self.assertEqual(sale["customer_fee_amount"], customer_fee(sale["sale_amount"], RATE))
            self.assertEqual(sale["customer_total_amount"], sale["sale_amount"] + sale["customer_fee_amount"])

    def test_sale_payment_and_provider_record_agree(self):
        payments = by(self.d["payment_transactions"], "merchant_reference")
        provider = by(self.d["provider_transactions"], "merchant_reference")
        self.assertEqual(len(provider), len(self.d["sales_ledger"]))
        for sale in self.d["sales_ledger"]:
            payment, record = payments[sale["merchant_reference"]], provider[sale["merchant_reference"]]
            self.assertEqual(payment["sale_id"], sale["sale_id"])
            self.assertEqual(payment["provider_txn_id"], record["provider_txn_id"])
            self.assertEqual(record["transaction_amount"], sale["customer_total_amount"])

    def test_batches_and_bank_links(self):
        bank = by(self.d["bank_transactions"], "settlement_batch_id")
        self.assertEqual(len(bank), len(self.d["settlement_batches"]))
        for batch in self.d["settlement_batches"]:
            lines = [t for t in self.d["provider_transactions"]
                     if t["settlement_batch_id"] == batch["settlement_batch_id"]]
            self.assertEqual(batch["transaction_count"], len(lines))
            self.assertEqual(batch["total_transaction_amount"], sum(t["transaction_amount"] for t in lines))
            self.assertIn(batch["settlement_batch_id"], bank)

    def test_customer_fee_pays_the_provider(self):
        sales = by(self.d["sales_ledger"], "merchant_reference")
        for txn in self.d["provider_transactions"]:
            sale = sales[txn["merchant_reference"]]
            self.assertEqual(txn["provider_fee_amount"], sale["customer_fee_amount"])
            self.assertEqual(txn["provider_settlement_amount"], sale["sale_amount"])
        for batch in self.d["settlement_batches"]:
            lines = [t for t in self.d["provider_transactions"]
                     if t["settlement_batch_id"] == batch["settlement_batch_id"]]
            for name in ("provider_fee_amount", "provider_settlement_amount"):
                self.assertEqual(batch[f"total_{name}"], sum(t[name] for t in lines))

    def test_scenarios_at_the_default_as_of_date(self):
        txns = by(self.d["provider_transactions"], "provider_txn_id")
        batches = by(self.d["settlement_batches"], "settlement_batch_id")
        bank = by(self.d["bank_transactions"], "settlement_batch_id")
        as_of = date.fromisoformat(CONFIG["as_of_date"])
        with (ROOT / "tests/expected_results.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual({r["scenario_id"] for r in rows}, {f"S0{n}" for n in range(1, 8)})
        for row in rows:
            record, expected = row["record_id"], int(row["expected_settlement_amount"])
            if row["level"] == "batch":
                self.assertEqual(batches[record]["total_provider_settlement_amount"], expected, record)
                received = bank[record]["bank_received_amount"]
                self.assertEqual(received, int(row["bank_received_amount"]), record)
                self.assertEqual(received - expected, int(row["variance_amount"]), record)
            else:
                txn = txns[record.replace("SAL", "PTX")]
                self.assertEqual(txn["provider_settlement_amount"], expected, record)
                self.assertEqual(txn["settlement_batch_id"], "", record)
                overdue = is_overdue(txn["txn_timestamp_utc"], 1, as_of)
                self.assertEqual(overdue, row["exception_reason"] == "missing_settlement", record)

    def test_only_s05_is_short(self):
        batches = by(self.d["settlement_batches"], "settlement_batch_id")
        short = {b["settlement_batch_id"] for b in self.d["bank_transactions"]
                 if b["bank_received_amount"] != batches[b["settlement_batch_id"]]["total_provider_settlement_amount"]}
        self.assertEqual(short, {"BAT-S05"})

    def test_moving_as_of_keeps_history(self):
        later = build({**CONFIG, "as_of_date": "2026-01-21"})
        for table in SQL_TABLES:
            self.assertEqual(later[table], self.d[table], table)
        txn = by(later["provider_transactions"], "provider_txn_id")["PTX-S07-1"]
        self.assertEqual(txn["settlement_batch_id"], "BAT-S07")
        early = build({**CONFIG, "as_of_date": "2026-01-10"})
        self.assertLess(len(early["sales_ledger"]), len(self.d["sales_ledger"]))
        sales = by(self.d["sales_ledger"], "sale_id")
        self.assertTrue(all(sales[r["sale_id"]] == r for r in early["sales_ledger"]))


class FileTests(unittest.TestCase):
    def test_deterministic_with_metadata_and_no_silent_overwrite(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            one, two = generate(CONFIG, Path(a)), generate(CONFIG, Path(b))
            meta = json.loads((one / "generation_metadata.json").read_text())
            for name, digest in meta["files"].items():
                self.assertEqual(hashlib.sha256((one / name).read_bytes()).hexdigest(), digest)
                self.assertEqual((one / name).read_bytes(), (two / name).read_bytes())
            generate(CONFIG, Path(a))
            with self.assertRaises(FileExistsError):
                generate({**CONFIG, "seed": 1}, Path(a))


class FakeCursor:
    """Stand-in for SQL Server. Tests the loader's logic, not the SQL or constraints."""
    def __init__(self):
        self.rows, self.found = {}, None

    def execute(self, sql, params):
        table = sql.split("dbo.")[1].split()[0]
        if sql.startswith("SELECT"):
            self.found = self.rows.get((table, *params))
        else:
            values = dict(zip(COLUMNS[table], params))
            self.rows[(table, *(values[k] for k in sqlserver.KEYS[table]))] = list(params)

    def fetchone(self):
        return self.found


class LoaderTests(unittest.TestCase):
    def test_rerun_inserts_nothing_and_change_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed = generate(CONFIG, Path(tmp)) / "seed"
            cursor = FakeCursor()
            self.assertEqual(sqlserver.load(cursor, seed)["sales_ledger"], 100)
            self.assertEqual(sum(sqlserver.load(cursor, seed).values()), 0)
            cursor.rows[("sales_ledger", "SAL-S01-1")][7] = Decimal("1")
            with self.assertRaises(RuntimeError):
                sqlserver.load(cursor, seed)


if __name__ == "__main__":
    unittest.main()
