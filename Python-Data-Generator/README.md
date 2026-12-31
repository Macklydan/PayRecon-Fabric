# PayRecon Fabric: first slice (version 0.3)

Synthetic data for a fictional electronics and accessories retailer. Nothing connects to Fabric.

## Business flow and architecture
A registered or guest customer orders products and pays by mobile money, with a fee added.
The provider records the payment and batches payouts; the bank records deposits.

SQL Server (merchant source) -> CSV export  \
                                             -> Bronze -> Silver -> reconciliation -> Gold -> Power BI
Generator (provider and bank CSV files)     /

Implemented: the source schema, generator, loader, export and tests.
Later: everything from Bronze onwards, including the reconciliation engine.

## Tables
| Table | One row per | Links |
| --- | --- | --- |
| customers | customer | |
| products | product | |
| provider_config | merchant, provider, channel | |
| sales_orders | order and invoice | customer |
| sales_order_items | order line, with price snapshot | order, product |
| sales_ledger | sale, the merchant's financial record | one order, provider_config |
| payment_transactions | payment (one per sale) | one ledger row, amounts enforced equal |
| provider_transactions | provider record | sale by merchant_reference, batch |
| settlement_batches | provider payout batch | |
| bank_transactions | bank credit (one per batch) | batch |

The first seven live in SQL Server. Column lists are in `payrecon/generate.py` (`COLUMNS`).
Amounts are whole XAF. Timestamps are UTC; business dates are Douala (UTC+1).

## Money
- sale_amount: products after discounts.
- customer_fee_amount: sale_amount x 1% (fictional), rounded up.
- customer_total_amount: the sum of the two. The provider records this amount (amount_basis).
- provider_fee_amount: equals customer_fee_amount. The provider keeps it as its charge.
- provider_settlement_amount: customer total minus the provider fee, so the sale amount.
- A batch's expected bank credit is the sum of its settlement amounts.

## Configuration (config/slice.json)
seed, total_sales, start_date, generation_days (length of the simulated timeline),
as_of_date (evaluation date; later events are hidden), merchant_id, provider_id, channel,
currency, customer_fee_rate, customer_fee_settlement_treatment,
settlement_delay_days. A payment is pending through its due date and overdue the next day.

## Scenarios at as_of_date 2026-01-20
| ID | What it shows | Expected |
| --- | --- | --- |
| S01, S04 | normal payment and batch | matched |
| S02 | fee of 100.01 rounds to 101; local date differs from UTC | matched |
| S03 | no batch after the due date | exception: missing_settlement |
| S05 | three-sale batch, bank 100 XAF short | batch exception: short_settlement |
| S06 | three sales in one batch | matched |
| S07 | due 2026-01-21 | pending |

## Run (PowerShell, from this folder)
Use a fresh folder. An `out` folder from version 0.2 has different files and the generator
will not overwrite it. Version 0.3 uses a new database, PayReconSourceV3.

    py -3.13 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt

Complete non-destructive validation (SQL Server test skipped):

    python -m unittest discover -s tests -v

Generate, create the database, load twice, export:

    python -m payrecon.generate
    sqlcmd -S localhost\SQLEXPRESS -E -C -b -i sql\01_schema.sql
    python -m payrecon.sqlserver load
    python -m payrecon.sqlserver load
    python -m payrecon.sqlserver export

The second load should report zero inserts. Then run the real SQL Server test (rolled back):

    $env:PAYRECON_SQL_INTEGRATION = "1"
    python -m unittest discover -s tests -p "test_integration*.py" -v
    Remove-Item Env:PAYRECON_SQL_INTEGRATION

Override the connection with PAYRECON_SQL_CONNECTION; keep it out of Git.
To advance time, change as_of_date and pass `--dir out\<date>` to load and export.

## Outputs (out/<as_of_date>/)
- seed: the seven SQL tables to load. fabric: provider, batch and bank files, plus the SQL exports.
- replay: an identical copy of the provider file, for testing ingestion later.
- test/scenario_catalogue.csv and tests/expected_results.csv: never give these to the engine.
- generation_metadata.json: config, run time and file hashes.

Three different things: the same config gives the same bytes (determinism); reloading SQL
inserts nothing (load idempotency); ingesting the replay file twice is **not yet tested**.

## Unresolved
Statuses of the individual sales inside a short batch; record-level duplicate definition; cutoffs, weekends and holidays.
tests/expected_results.csv was drafted by Claude and needs your review.
