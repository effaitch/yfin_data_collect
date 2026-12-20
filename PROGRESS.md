# Progress & Roadmap: yfin_data_collect

This file tracks the implementation of features and planned optimizations for the Yahoo Finance Data Collection service.

---

## 📈 Current Status

- **2026-12-20**: every stored daily series sits on Yahoo's current adjustment base (YFIN-ADJUSTMENT-BASE-01: 125,349
  rows replaced, 32 inserted; the weekly job now replaces re-based and revised rows). Open: daily bars still arrive
  once a week (Saturday 12:10 UTC); the crypto tickers' Saturday bar is unfinished until the next run replaces it.

- **2026-11-24**: daily rows Yahoo returned without prices are no longer stored, and the 36 stored ones (Fridays
  2026-11-13 and 11-20) are filled (DATA-YFIN-FRIDAY-CLOSE-01). `^NDX` history is in the table. Open: stored rows of
  different weeks can sit on different adjustment bases (YFIN-ADJUSTMENT-BASE-01); daily bars arrive once a week.

- **Architecture**: Service-based (no Docker) - optimized for small micro VMs.
- **Automation**: Fully automated weekend cron job via `run_weekend_job.sh`.
- **Data Integrity**: Integrated quality checks with visual reports.
- **Connectivity**: Verified connectivity to local PostgreSQL (localhost:55432) and BigQuery.
- **Host (2026-11-11)**: the weekend job and `realtime_volume_sync.py` now run on the **VPS** (operator: collection on
  the VPS only); the laptop receives `yfin` through the trading_backup_sync hourly copy. The laptop cron lines stay on
  until after 2026-11-15 10:00 UTC, then go off.

---

## ✅ Completed Features

### Phase 1: Core Infrastructure
- [x] Data collection script for daily and intraday data using `yfinance`.
- [x] Sequential orchestration via `service.py`.
- [x] Incremental logic: only fetch data after the latest timestamp in the destination.

### Phase 2: Automation & Persistence
- [x] Weekend cron job setup.
- [x] Local PostgreSQL upload (TimescaleDB hypertable support).
- [x] Google Cloud BigQuery upload integration.

### Phase 3: Quality & Reliability
- [x] Data Quality Monitor with HTML reports and Plotly charts.
- [x] Enhanced error handling: one failure does not stop the entire pipeline.
- [x] Configuration validation script (`validate_config.py`).

---

## 🚀 Planned Optimizations

### 1. Documentation Reorganization (In Progress)
- [x] Create `docs/` folder and move legacy guides.
- [x] Implement `PROGRESS.md` for feature tracking.
- [x] Summarize chat logs into `docs/sessions/`.
- [x] Standardize `CHANGELOGS.md`.

### 2. Pipeline Simplification
- [x] **Parquet Integration**: Replaced CSV files with Parquet for faster read/write and reduced disk footprint (~75% reduction).
- [ ] **Single-Core Optimization**: Explicitly limit Python processes to a single core to ensure stability on micro-VMs.
- [x] **Memory Optimization**: Refactored `backfill_combined_csv_local.py` to process files individually, avoiding large memory allocations.
- [ ] **Direct-to-DB Path**: Review if raw data can be streamed more directly to PostgreSQL to reduce intermediate file hops.

### 3. Resilience & Monitoring
- [ ] **Health Alerts**: Add simple webhook/email notifications if a weekend job fails.
- [ ] **Parallel Ticker Fetching**: (Low priority) Evaluate if single-core fetching is fast enough for the growing ticker list.

---

## 🛠️ Implementation Log

| Feature | Date | Status | Notes |
|---------|------|--------|-------|
| Documentation Structure | 2026-03-23 | ✅ | Created docs/, PROGRESS.md, and sessions/ |
| CFD vs Spread Bet Epic Alignment | 2026-03-23 | ✅ | Verified data flow for both account types |
| Parquet Migration | 2026-03-24 | ✅ | 75% disk reduction (2.5GB -> 581MB) |
| BigQuery Integration | 2025-12-25 | ✅ | Verified end-to-end cloud backup |
| Untrack `.venv/` + monitor fix (move to VPS) | 2026-11-11 | ✅ | `63ffeeb4`; session `docs/sessions/2026-11-11-untrack-venv-monitor-fix.md` |
| Nasdaq-100 (`^NDX`) in the daily list | 2026-11-22 | ✅ | For the context library's US100 moves; first rows due Sat 2026-11-28 02:00 UTC |
