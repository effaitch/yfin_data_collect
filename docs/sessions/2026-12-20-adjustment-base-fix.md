# YFIN-ADJUSTMENT-BASE-01 — stored daily series brought onto Yahoo's current adjustment base (VPS, 2026-12-20)

## Fault

`yf.download(..., auto_adjust=True)` returns the whole history re-based after every dividend or split. The weekly job
added only dates the master file lacked and the upload sent only rows after the latest stored one, so rows of
different weeks sat on different bases and a bar stored on a run day (2026-11-11, the day the jobs moved to the VPS;
crypto Saturdays) was kept unfinished for good.

Measured 2026-12-20 (fresh download vs the table, relative tolerance 1e-5): 14 shares differed over their whole
history (AAPL 11,577 rows, AIG 13,601, ALL 8,430, BAC 13,562, GOOG 5,611, GS 6,936, LLY 13,727, META 3,663 (up to
2.2 %), MSFT 10,252, NVDA 7,008 (1.5 %), PRU 6,276, PYPL 2,872, SCHW 9,861, TFC 11,760); every other ticker on
2026-11-11 and a few recent days (futures and the shares with a dividend in the last weeks); crypto: 9 unfinished
bars and 6 missing weekend days each. Yahoo no longer returns 17 stored days (10 `^GSPC`, 7 FX) — kept.

## Fix (weekly job)

- `src/DailyDataHandler.py`: `restated_rows(master, download)`; in `check_new_date` a stored day whose open, high, low,
  close or volume differs from the download beyond `REBASE_REL_TOL` is replaced by the download, the master becomes
  the download plus the days Yahoo dropped, and the changed rows go to the processed file with the new ones.
- `src/backfill_combined_parquet_local.py`: `get_stored_closes_pg` (daily series only), `rebased_mask`,
  `select_rows_to_upload(..., stored_closes)` sends rows whose stored close differs; `upload_query` replaces a stored
  row where its close is empty **or differs** from the new value (`abs(diff) > 1e-5 × new`).
- Tests: 16 pass (`tests/test_daily_master_file.py` — the old "keeps its first version" test now asserts the
  replacement; `tests/test_backfill_upload.py` +3; `tests/test_rebase_daily.py` new).

## One-off repair

`src/rebase_daily.py` (wrapper job `yfin_rebase_daily`, dry run unless `APPLY=1`): per ticker one full download,
compare, back up the old and new rows to `~/.local/state/yfin_rebase/yfin_1d_<ticker>_<stamp>.csv.gz` (0600), replace
and insert, rewrite the master parquet. Dry run 21:27Z: replace 125,349, insert 32, stored-only kept 17. **Applied
21:28–21:29Z** (57 backup files, 9.1 MB). Second dry run 21:29Z: 3 rows differ — the three crypto tickers' bar for
2026-12-20, the day in progress; the weekly job replaces it next Saturday (this is fault 6(b) of the ticket, closed by
the same rule). `yfin` readers: the context library's checks and the laptop's copy (BigQuery follows); no trading
decision reads the table.

## For the laptop

The restate reaches back to each share's first row, so the laptop's 30-day re-read will not pick it up: run the
full `yfin` re-read (`migrate_data.py --table yfin --full`, as its own note of 2026-12-12 says) and let the monthly
BigQuery compare, or a full BigQuery reload, follow.
