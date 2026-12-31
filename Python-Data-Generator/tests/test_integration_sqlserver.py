"""Runs against real SQL Server. Everything is rolled back."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from payrecon import sqlserver
from payrecon.generate import generate

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "config/slice.json").read_text())


@unittest.skipUnless(os.environ.get("PAYRECON_SQL_INTEGRATION") == "1", "SQL Server test not requested")
class SqlServerTests(unittest.TestCase):
    def test_load_twice_and_constraints(self):
        import pyodbc
        connection = sqlserver.connect()
        try:
            cursor = connection.cursor()
            with tempfile.TemporaryDirectory() as tmp:
                seed = generate(CONFIG, Path(tmp)) / "seed"
                sqlserver.load(cursor, seed)
                self.assertEqual(sum(sqlserver.load(cursor, seed).values()), 0)
            with self.assertRaises(pyodbc.IntegrityError):  # second payment for one sale
                cursor.execute(
                    "INSERT INTO dbo.payment_transactions SELECT 'PAY-DUP', sale_id, 'MREF-DUP', provider_id, "
                    "channel, currency, sale_amount, customer_fee_amount, customer_total_amount, "
                    "initiated_at_utc, completed_at_utc, source_status, payment_status, provider_txn_id "
                    "FROM dbo.payment_transactions WHERE payment_id = 'PAY-S01-1'")
        finally:
            connection.rollback()
            connection.close()


if __name__ == "__main__":
    unittest.main()
