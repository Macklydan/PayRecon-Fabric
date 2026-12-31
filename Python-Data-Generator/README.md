# PayRecon Fabric: first slice, local setup

Synthetic data only. Nothing here connects to Fabric.

## Needs
- Python 3.10 or later
- SQL Server 2022 (Developer or Express edition) and `sqlcmd`
- Microsoft ODBC Driver 18 for SQL Server
- `pyodbc` (the only third-party package)

Commands assume Windows with Windows authentication, run from this folder.
For another setup, set PAYRECON_SQL_CONNECTION outside source control.

## Run
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

    python -m unittest discover -s tests -v
    python -m payrecon.generate
    sqlcmd -S localhost -E -C -b -i sql\01_schema.sql
    python -m payrecon.sqlserver load
    python -m payrecon.sqlserver load
    python -m payrecon.sqlserver export

For a named instance such as SQL Express, use `-S localhost\SQLEXPRESS` and change
`Server=` in the connection string.

## Expected output
- First load: provider_config inserted 1; sales_ledger inserted 100.
- Second load: inserted 0, already present 1 and 100.
- out/fabric: sales_ledger, provider_config, provider_transactions (100 rows),
  settlement_batches, bank_statement. These are the files for Fabric later.
- out/replay: identical second delivery of the provider file.
- out/test and tests/expected_results.csv: never give these to the engine.
- out/generation_metadata.json: seed, config, run time and file hashes.

If you change the seed or config after loading, the load stops on the first
changed row. Drop the PayReconSource database and run the setup again.

## Choices that need your approval (config/slice.json)
- fee_rate 2%: fictional, not a real MTN or Orange rate.
- settlement_delay_days 2, counted as calendar days: a placeholder.
- as_of_date 2026-12-23: the date results are judged at.
- Rounding: none. XAF has no decimals; a fee that is not a whole number stops the run.
- Replay: only a byte-identical file is covered. Duplicate records are not yet defined.
- S05: results are asserted for the batch only, not its individual sales.

## Limits
- tests/expected_results.csv was drafted by Claude. Check the arithmetic yourself
  before treating it as independent.
- No reconciliation engine yet, so statuses in expected_results are not tested.
- The load test uses a stand-in cursor, not SQL Server.
