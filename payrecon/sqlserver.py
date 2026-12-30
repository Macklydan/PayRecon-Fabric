"""Load the seed CSVs into SQL Server, then export the source tables to CSV.

python -m payrecon.sqlserver load
python -m payrecon.sqlserver export
Uses Windows authentication by default; override with PAYRECON_SQL_CONNECTION.
"""
import csv
import os
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

DEFAULT_CONNECTION = ("Driver={ODBC Driver 18 for SQL Server};Server=localhost;"
                      "Database=PayReconSource;Trusted_Connection=yes;TrustServerCertificate=yes")

# table -> (seed file, export file, primary key)
TABLES = {
    "provider_config": ("provider_config_seed.csv", "provider_config.csv", ("merchant_id", "provider_id")),
    "sales_ledger": ("sales_ledger_seed.csv", "sales_ledger.csv", ("sale_id",)),
}


def typed(column: str, value: str):
    if column == "sale_timestamp_utc":
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    if column in ("gross_amount", "fee_rate"):
        return Decimal(value)
    if column == "settlement_delay_days":
        return int(value)
    return value


def as_text(column: str, value) -> str:
    if column == "sale_timestamp_utc":
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(value)


def load(cursor, seed_dir: Path) -> None:
    """Insert missing rows. An identical row is skipped; a changed one stops the load."""
    for table, (seed_file, _, key) in TABLES.items():
        inserted = skipped = 0
        with (seed_dir / seed_file).open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                row = {c: typed(c, v) for c, v in raw.items()}
                where = " AND ".join(f"{c} = ?" for c in key)
                cursor.execute(f"SELECT {', '.join(row)} FROM dbo.{table} WHERE {where}",
                               [row[c] for c in key])
                found = cursor.fetchone()
                if found is None:
                    marks = ", ".join("?" for _ in row)
                    cursor.execute(f"INSERT INTO dbo.{table} ({', '.join(row)}) VALUES ({marks})",
                                   list(row.values()))
                    inserted += 1
                elif list(found) == list(row.values()):
                    skipped += 1
                else:
                    raise RuntimeError(f"{table} {[row[c] for c in key]} differs from the stored row")
        print(f"{table}: inserted {inserted}, already present {skipped}")


def export(cursor, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for table, (_, export_file, key) in TABLES.items():
        cursor.execute(f"SELECT * FROM dbo.{table} ORDER BY {', '.join(key)}")
        columns = [d[0] for d in cursor.description]
        with (out_dir / export_file).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            count = 0
            for record in cursor:
                writer.writerow([as_text(c, v) for c, v in zip(columns, record)])
                count += 1
        print(f"{table}: exported {count} rows to {out_dir / export_file}")


def main() -> None:
    if sys.argv[1:] not in (["load"], ["export"]):
        sys.exit("Usage: python -m payrecon.sqlserver load|export")
    import pyodbc  # imported here so the generator and tests do not need it

    connection = pyodbc.connect(os.environ.get("PAYRECON_SQL_CONNECTION", DEFAULT_CONNECTION))
    try:
        if sys.argv[1] == "load":
            load(connection.cursor(), Path("out/seed"))
            connection.commit()  # all or nothing
        else:
            export(connection.cursor(), Path("out/fabric"))
    finally:
        connection.close()


if __name__ == "__main__":
    main()
