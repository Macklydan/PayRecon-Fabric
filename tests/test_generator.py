import csv
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from payrecon import sqlserver
from payrecon.generate import generate

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config/slice.json").read_text())


def read(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        generate(CONFIG, cls.out)
        cls.sales = read(cls.out / "seed/sales_ledger_seed.csv")
        cls.txns = read(cls.out / "fabric/provider_transactions.csv")
        cls.batches = read(cls.out / "fabric/settlement_batches.csv")
        cls.bank = read(cls.out / "fabric/bank_statement.csv")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_volume_and_unique_ids(self):
        self.assertEqual(len(self.sales), CONFIG["total_sales"])
        for rows, key in ((self.sales, "sale_id"), (self.txns, "provider_txn_id"),
                          (self.batches, "settlement_batch_id"), (self.bank, "bank_txn_id")):
            self.assertEqual(len({r[key] for r in rows}), len(rows), key)

    def test_one_sale_one_transaction(self):
        sales = sorted((r["merchant_reference"], r["gross_amount"]) for r in self.sales)
        txns = sorted((r["merchant_reference"], r["gross_amount"]) for r in self.txns)
        self.assertEqual(sales, txns)

    def test_batches_add_up_and_have_one_bank_credit(self):
        for batch in self.batches:
            lines = [t for t in self.txns if t["settlement_batch_id"] == batch["settlement_batch_id"]]
            self.assertEqual(len(lines), int(batch["transaction_count"]))
            for name in ("gross", "fee", "net"):
                self.assertEqual(sum(int(t[f"{name}_amount"]) for t in lines), int(batch[f"total_{name}"]))
            credits = [b for b in self.bank if b["bank_reference"] == batch["payout_reference"]]
            self.assertEqual(len(credits), 1)
        self.assertEqual(len(self.bank), len(self.batches))

    def test_data_agrees_with_hand_calculated_amounts(self):
        for expected in read(ROOT / "tests/expected_results.csv"):
            record = expected["record_id"]
            if expected["level"] == "batch":
                batch = next(b for b in self.batches if b["settlement_batch_id"] == record)
                credit = next(b for b in self.bank if b["bank_reference"] == batch["payout_reference"])
                self.assertEqual(batch["total_net"], expected["expected_net_xaf"], record)
                self.assertEqual(credit["amount"], expected["actual_bank_xaf"], record)
                self.assertEqual(int(credit["amount"]) - int(batch["total_net"]), int(expected["variance_xaf"]))
            else:
                txn = next(t for t in self.txns if t["provider_txn_id"] == record.replace("SAL", "PTX"))
                self.assertEqual(txn["net_amount"], expected["expected_net_xaf"], record)
                self.assertEqual(txn["settlement_batch_id"], "", record)

    def test_missing_is_past_window_and_s07_is_inside_it(self):
        as_of = date.fromisoformat(CONFIG["as_of_date"])
        window = timedelta(days=CONFIG["settlement_delay_days"])
        day = {t["provider_txn_id"]: date.fromisoformat(t["txn_timestamp_utc"][:10]) for t in self.txns}
        self.assertLess(day["PTX-S03-1"] + window, as_of)
        self.assertGreater(day["PTX-S07-1"] + window, as_of)

    def test_redelivery_is_byte_identical(self):
        self.assertEqual((self.out / "fabric/provider_transactions.csv").read_bytes(),
                         (self.out / "replay/provider_transactions_redelivery.csv").read_bytes())

    def test_same_seed_same_files_and_new_seed_keeps_scenarios(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            generate(CONFIG, Path(a))
            generate({**CONFIG, "seed": 1}, Path(b))
            name = "fabric/provider_transactions.csv"
            self.assertEqual((Path(a) / name).read_bytes(), (self.out / name).read_bytes())
            other = read(Path(b) / name)
            self.assertNotEqual(other, self.txns)
            scenario = lambda rows: [r for r in rows if not r["provider_txn_id"].startswith("PTX-BG")]
            self.assertEqual(scenario(other), scenario(self.txns))

    def test_refuses_a_fee_that_needs_rounding(self):
        with tempfile.TemporaryDirectory() as a, self.assertRaises(ValueError):
            generate({**CONFIG, "fee_rate": "0.01337"}, Path(a))


class FakeCursor:
    """Stands in for SQL Server: checks the load logic only, not the SQL."""
    def __init__(self):
        self.rows = {}
        self.found = None

    def execute(self, sql, params):
        table = sql.split("dbo.")[1].split()[0]
        width = len(sqlserver.TABLES[table][2])
        if sql.startswith("SELECT"):
            self.found = self.rows.get((table, *params))
        else:
            self.rows[(table, *params[:width])] = list(params)

    def fetchone(self):
        return self.found


class LoadReplayTests(unittest.TestCase):
    def test_reload_adds_nothing_and_changed_row_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            generate(CONFIG, Path(tmp))
            cursor = FakeCursor()
            sqlserver.load(cursor, Path(tmp) / "seed")
            count = len(cursor.rows)
            sqlserver.load(cursor, Path(tmp) / "seed")
            self.assertEqual(len(cursor.rows), count)
            cursor.rows[("sales_ledger", "SAL-S01-1")][-2] = 1
            with self.assertRaises(RuntimeError):
                sqlserver.load(cursor, Path(tmp) / "seed")


if __name__ == "__main__":
    unittest.main()
