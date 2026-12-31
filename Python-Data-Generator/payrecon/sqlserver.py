"""Load seed CSVs into SQL Server and export them again.

python -m payrecon.sqlserver load   [--dir out/2026-01-20]
python -m payrecon.sqlserver export [--dir out/2026-01-20]
"""
import argparse
import csv
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .generate import COLUMNS, SQL_TABLES
from .rules import UTC_FORMAT

DEFAULT_CONNECTION = (r"Driver={ODBC Driver 18 for SQL Server};Server=localhost\SQLEXPRESS;"
                      "Database=PayReconSourceV3;Trusted_Connection=yes;TrustServerCertificate=yes")
KEYS = {name: COLUMNS[name][:1] for name in SQL_TABLES}
KEYS["provider_config"] = ["merchant_id", "provider_id", "channel"]
DECIMALS = {"unit_selling_price", "cost_price", "line_total", "amount_due", "customer_fee_rate"}
INTEGERS = {"quantity", "settlement_delay_days"}


def connect():
    import pyodbc  # only needed when talking to SQL Server
    return pyodbc.connect(os.environ.get("PAYRECON_SQL_CONNECTION", DEFAULT_CONNECTION), autocommit=False)


def typed(column: str, value: str):
    if value == "":
        return None
    if column.endswith("_utc"):
        return datetime.strptime(value, UTC_FORMAT)
    if column in DECIMALS or column.endswith("_amount"):
        return Decimal(value)
    return int(value) if column in INTEGERS else value


def load(cursor, seed_dir: Path) -> dict:
    """Insert missing rows, skip identical ones, fail on changed ones. The caller commits."""
    inserted = {}
    for table in SQL_TABLES:
        columns, key = COLUMNS[table], KEYS[table]
        where = " AND ".join(f"{c} = ?" for c in key)
        select = f"SELECT {', '.join(columns)} FROM dbo.{table} WHERE {where}"
        insert = f"INSERT INTO dbo.{table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})"
        inserted[table] = 0
        with (seed_dir / f"{table}.csv").open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                row = {c: typed(c, raw[c]) for c in columns}
                cursor.execute(select, [row[c] for c in key])
                found = cursor.fetchone()
                if found is None:
                    cursor.execute(insert, [row[c] for c in columns])
                    inserted[table] += 1
                elif list(found) != [row[c] for c in columns]:
                    raise RuntimeError(f"{table} {[row[c] for c in key]} differs from the stored row")
    return inserted


def export(cursor, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for table in SQL_TABLES:
        cursor.execute(f"SELECT {', '.join(COLUMNS[table])} FROM dbo.{table} "
                       f"ORDER BY {', '.join(KEYS[table])}")
        with (out_dir / f"{table}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(COLUMNS[table])
            for record in cursor.fetchall():
                writer.writerow([v.strftime(UTC_FORMAT) if isinstance(v, datetime) else v for v in record])
        print(f"exported {out_dir / (table + '.csv')}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["load", "export"])
    parser.add_argument("--dir", default="out/2026-01-20")
    args = parser.parse_args()
    connection = connect()
    try:
        if args.action == "load":
            counts = load(connection.cursor(), Path(args.dir) / "seed")
            connection.commit()
            print("Inserted:", counts)
        else:
            export(connection.cursor(), Path(args.dir) / "fabric")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    main()
