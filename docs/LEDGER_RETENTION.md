# Execution history retention

Successful non-mutating context.list, bridge.info, docs.status and job.status calls return full snapshots without adding execution history. Failed calls remain auditable.

By default the worker expires terminal execution runs older than 90 days. Set EDA_LEDGER_RETENTION_DAYS to 1 through 36500 in each local or SSH worker environment before launch. Export evidence before the cutoff when longer storage is needed. Invalid settings skip automatic expiry with a warning.

Each audited finalization scans up to 16 finalized runs. The cursor survives restarts. Expiry is gradual and pauses while idle. Preview a batch of up to 256 finalized runs with the following command.

    eda-runtime ledger prune execution.sqlite3 --days 90

Add --apply to delete eligible runs. Pass --after with the returned next value for another batch, until next is null. Preview initializes ledger metadata but removes no history. Use a backup before manual maintenance.

Only completed, failed or cancelled requests with verified chains and final hashes are eligible. Offset timestamps and fractional seconds are supported. Unverifiable chains remain intact and are counted under `unverified`. A failed database transaction rolls back. Unfinished or accepted requests and active claims are protected. Idempotency keys and replay responses are retained independently so old retries cannot repeat edits. This policy covers ExecutionLedger, excluding separate job stores, artifacts and vendor logs. SQLite reuses free pages. File size may stay unchanged. No automatic VACUUM runs.

Update the Runtime package in every environment running a Bridge worker. Refresh bundled SSH kernels and reload idle workers. Updating the controller alone cannot change an older worker.
