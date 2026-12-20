#!/usr/bin/env python3
"""YFIN-ADJUSTMENT-BASE-01 — bring every stored daily `yfin` series onto Yahoo's current adjustment base (one-off repair).

For each ticker with daily rows in the table: download the full adjusted history once, compare it with the stored
rows, save every row that will change or be added to a gzip CSV under ~/.local/state/yfin_rebase/, then (with
--apply) replace the differing rows' open/high/low/close/volume and insert the days the table lacks. Rows Yahoo no
longer returns are kept and counted. The master parquet of each changed ticker is rewritten from the download so the
weekly job starts from the same values (the job itself now replaces re-based rows: DailyDataHandler.restated_rows,
backfill_combined_parquet_local.select_rows_to_upload).

Database settings come from the environment (DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT), loaded by the cron
wrapper from the 0600 env file; nothing here prints a value. Default is a dry run.

    run_moved_collector.sh yfin_rebase_daily            # dry run: counts per ticker, nothing written
    APPLY=1 run_moved_collector.sh yfin_rebase_daily    # apply
"""
from __future__ import annotations

import argparse
import gzip
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import psycopg2
import yfinance as yf
from psycopg2.extras import execute_values

REBASE_REL_TOL = 1e-5
STATE_DIR = Path(os.path.expanduser("~/.local/state/yfin_rebase"))
MASTER_DIR = Path(__file__).resolve().parents[1] / "all_ohclv_data" / "transf_data"
COLS = ["Open", "High", "Low", "Close", "Volume"]

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("yfin_rebase")


def connect():
    return psycopg2.connect(dbname=os.environ["DB_NAME"], user=os.environ["DB_USER"],
                            password=os.environ["DB_PASSWORD"], host=os.environ["DB_HOST"], port=os.environ["DB_PORT"])


def fresh_history(ticker: str) -> pd.DataFrame | None:
    """Yahoo's current adjusted daily history, indexed by UTC-midnight timestamp, complete rows only."""
    d = yf.download(ticker, interval="1d", period="max", auto_adjust=True, progress=False)
    if d is None or d.empty:
        return None
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = [c[0] for c in d.columns]
    d = d[[c for c in COLS if c in d.columns]].copy()
    d = d[d["Close"].notna()]
    d.index = pd.to_datetime(d.index).tz_localize(None).normalize().tz_localize("UTC")
    d.index.name = "timestamp"
    return d


def stored_rows(cur, ticker: str) -> pd.DataFrame:
    cur.execute("SELECT timestamp, open, high, low, close, volume FROM yfin WHERE ticker = %s AND timeframe = '1d' "
                "ORDER BY timestamp", (ticker,))
    df = pd.DataFrame(cur.fetchall(), columns=["timestamp", "Open", "High", "Low", "Close", "Volume"])
    if df.empty:
        return df.set_index("timestamp")
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.set_index("timestamp")


def plan_changes(stored: pd.DataFrame, fresh: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """(rows to replace, rows to insert, count of stored-only days). A row is replaced when any price or the volume
    differs from the download beyond REBASE_REL_TOL, or when its stored close is missing."""
    common = stored.index.intersection(fresh.index)
    s, f = stored.loc[common], fresh.loc[common]
    differs = pd.Series(False, index=common)
    for col in ("Open", "High", "Low", "Close"):
        sv, fv = pd.to_numeric(s[col], errors="coerce"), pd.to_numeric(f[col], errors="coerce")
        differs |= sv.isna() | ((sv - fv).abs() > REBASE_REL_TOL * fv.abs()).fillna(False)
    sv, fv = pd.to_numeric(s["Volume"], errors="coerce"), pd.to_numeric(f["Volume"], errors="coerce")
    differs |= ((sv - fv).abs() > REBASE_REL_TOL * fv.abs().clip(lower=1.0)).fillna(False)
    replace = f.loc[differs[differs].index]
    insert = fresh.loc[fresh.index.difference(stored.index)]
    stored_only = len(stored.index.difference(fresh.index))
    return replace, insert, stored_only


def backup(ticker: str, stored: pd.DataFrame, replace: pd.DataFrame, insert: pd.DataFrame, stamp: str) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = STATE_DIR / f"yfin_1d_{ticker}_{stamp}.csv.gz"
    old = stored.loc[replace.index].assign(kind="replaced_old")
    new = replace.assign(kind="replaced_new")
    ins = insert.assign(kind="inserted")
    with gzip.open(path, "wt") as fh:
        pd.concat([old, new, ins]).reset_index().to_csv(fh, index=False)
    os.chmod(path, 0o600)
    return path


def write_rows(conn, ticker: str, rows: pd.DataFrame) -> int:
    if rows.empty:
        return 0
    tuples = [(ticker, "1d", ts.to_pydatetime(), float(r.Open), float(r.High), float(r.Low), float(r.Close),
               None if pd.isna(r.Volume) else float(r.Volume)) for ts, r in rows.iterrows()]
    sql = ("INSERT INTO yfin (ticker, timeframe, timestamp, open, high, low, close, volume) VALUES %s "
           "ON CONFLICT (ticker, timeframe, timestamp) DO UPDATE SET open = EXCLUDED.open, high = EXCLUDED.high, "
           "low = EXCLUDED.low, close = EXCLUDED.close, volume = COALESCE(EXCLUDED.volume, yfin.volume)")
    with conn.cursor() as cur:
        execute_values(cur, sql, tuples)
    conn.commit()
    return len(tuples)


def rewrite_master(ticker: str, fresh: pd.DataFrame) -> None:
    """Make the weekly job's master file equal to the download (same layout the handler writes: date index)."""
    path = MASTER_DIR / f"{ticker}_1d.parquet"
    if not path.exists():
        return
    out = fresh.copy()
    out.index = [ts.date() for ts in out.index]
    out.index.name = "Date"
    existing = pd.read_parquet(path)
    out = out[[c for c in existing.columns if c in out.columns]]
    out.to_parquet(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    ap.add_argument("--tickers", nargs="*", help="limit to these tickers")
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    conn = connect()
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT ticker FROM yfin WHERE timeframe = '1d' ORDER BY 1")
        tickers = [r[0] for r in cur.fetchall()]
    if args.tickers:
        tickers = [t for t in tickers if t in set(args.tickers)]
    tot_rep = tot_ins = tot_only = 0
    log.info("%s — %d tickers", "APPLY" if args.apply else "DRY RUN", len(tickers))
    for t in tickers:
        try:
            fresh = fresh_history(t)
        except Exception as e:  # network or vendor fault: leave the ticker as it is
            log.warning("%s — download failed (%s); left as stored", t, str(e)[:80])
            continue
        if fresh is None:
            log.warning("%s — Yahoo returned nothing; left as stored", t)
            continue
        with conn.cursor() as cur:
            stored = stored_rows(cur, t)
        replace, insert, only = plan_changes(stored, fresh)
        tot_rep += len(replace); tot_ins += len(insert); tot_only += only
        span = f"{replace.index.min().date()} → {replace.index.max().date()}" if len(replace) else "-"
        log.info("%-10s stored %6d fresh %6d replace %6d (%s) insert %3d stored-only %3d", t, len(stored), len(fresh),
                 len(replace), span, len(insert), only)
        if args.apply and (len(replace) or len(insert)):
            b = backup(t, stored, replace, insert, stamp)
            n = write_rows(conn, t, pd.concat([replace, insert]))
            rewrite_master(t, fresh)
            log.info("%-10s %d rows written; backup %s", t, n, b.name)
        time.sleep(0.3)
    conn.close()
    log.info("total: replace %d insert %d stored-only kept %d (%s)", tot_rep, tot_ins, tot_only,
             "written" if args.apply else "dry run, nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
