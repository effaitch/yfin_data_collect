# Changelog

---

## [Fix] — 2026-12-20 (adjustment base: YFIN-ADJUSTMENT-BASE-01)

- `src/DailyDataHandler.py`: a stored day whose values differ from the download (Yahoo re-based the history after a
  dividend or split, or revised a bar) is replaced by the download; days Yahoo dropped are kept.
- `src/backfill_combined_parquet_local.py`: daily rows whose stored close differs from the file's are sent again and
  replaced (`upload_query` WHERE close empty or differs beyond 1e-5 relative).
- `src/rebase_daily.py` (new, one-off; wrapper job `yfin_rebase_daily`): 125,349 rows replaced and 32 inserted on
  2026-12-20, backups under `~/.local/state/yfin_rebase/`. 16 tests pass. Session
  `docs/sessions/2026-12-20-adjustment-base-fix.md`.

## [Fix] — 2026-11-24 (daily rows without prices: DATA-YFIN-FRIDAY-CLOSE-01)

- `src/DailyDataHandler.py`: a downloaded row without a close is not added to the master file, and a stored one is
  replaced by the complete row.
- `src/backfill_combined_parquet_local.py`: rows without a close are not sent; stored rows without a close are sent
  again and filled (`ON CONFLICT … DO UPDATE … WHERE` the stored close is empty). Complete stored rows are untouched.
- 6 new tests (9 pass). Job run by hand on the VPS: 36 empty rows of 2026-11-13 and 11-20 filled; `^NDX` history
  loaded (10,367 rows).
- Session: `docs/sessions/2026-11-24-friday-close-fix.md`.

## [Config] — 2026-11-22 (Nasdaq-100 added to the daily list)

- `ticker.json`: `^NDX` added to `index_tickers` (61 tickers). The context library on trading_system needs a
  maintained Nasdaq-100 daily series to fill the price moves of new US100 entries; the database held only the
  Nasdaq Composite (`^IXIC`).
- No schema change. The weekend job downloads the full history of a new ticker (`period="max"`); first rows are
  expected from the run of Saturday 2026-11-28 02:00 UTC.
- Tests: 3 passed.

---

## [Maintenance] — 2026-11-11 (collection moves to the VPS)

### Changed
- **`.venv/` and `__pycache__/` untracked** (28,975 paths; `.gitignore` adds `.venv/`, `__pycache__/`, `*.pyc`). The
  repo had committed its 1 GB virtual environment.
- **`run_weekend_job.sh`** uses `/home/farq/projects/.venv` where it exists (VPS), else `demo_trader/.venv` (laptop).

### Fixed
- **`src/data_quality_monitor.py`**: daily parquet files keep their date in an unnamed index (`datetime.date`
  objects), so neither the `Date` nor the `Datetime` branch matched and every daily file raised `KeyError`.
  New `with_date_column(df)` handles named columns, a named index and the unnamed date index. Tests
  `tests/test_data_quality_monitor.py` (3).

---

## [Optimization] — 2026-03-24 (Parquet Migration & Disk Optimization)

### Added
- **Real-Time Proxy Volume Sync**: Created `src/realtime_volume_sync.py` to fetch high-frequency volume data (1m, 5m, 15m, 1h) from Yahoo Finance.
- **Database Schema Update**: Added a unique index on `yfin (ticker, timeframe, timestamp)` to support efficient `ON CONFLICT` updates.
- **Cron Automation**: Added a 5-minute cron job to ensure volume data is always fresh for the `demo_trader` bot.
...
- **Parquet Migration**: Transitioned all intermediate data storage from `.csv` to `.parquet`.
- **Disk Optimization**: Reduced data folder footprint by ~75% (2.5GB -> 581MB).
- **MultiIndex Handling**: Refactored `IntradayDataHandler` and `DailyDataHandler` to correctly flatten yfinance MultiIndex columns, preventing schema issues.
- **Script Renaming**: 
  - `backfill_combined_csv_local.py` -> `backfill_combined_parquet_local.py`
  - `combine_transf_csv_for_upload.py` -> `combine_transf_parquet_for_upload.py`

### Validated
- Verified full pipeline (Collection -> Cleaning -> DB Upload) works with Parquet files.
- Successfully uploaded 83,000+ new rows to PostgreSQL using the new Parquet-based logic.

---

## [Optimization] — 2026-03-23 (Memory Efficiency & Documentation Reorg)

### Added
- **PROGRESS.md**: High-level roadmap and feature tracking in the root.
- **Session Logs**: Historical development context now stored in `docs/sessions/`.
- **Mandatory Documentation Policy**: Explicit rules in `AGENTS.md` for keeping documentation in sync with code changes.

### Changed
- **Memory Optimization**: Refactored `src/backfill_combined_csv_local.py` to process and upload CSV files individually. This prevents the bot from crashing on low-memory micro-VMs when handling large datasets.
- **Documentation Structure**: Moved legacy guides and analysis files into the `docs/` folder for a cleaner root directory.

### Validated
- Verified `backfill_combined_csv_local.py` still identifies new data correctly and ignores duplicates using `ON CONFLICT DO NOTHING`.

---

## Version 3.0 - Weekend Cron Job Automation (2025-12-25)

### Major Changes

- **Automated Weekend Scheduling**: New cron job setup for automated weekend data collection
- **Simplified Cloud Storage**: Removed GCS Parquet upload, keeping only BigQuery for cloud storage
- **Refactored Service Script**: Complete rewrite of `service.py` to run scripts sequentially via subprocess

### New Features

#### Weekend Cron Job Automation ✅
- Created `run_weekend_job.sh` script that activates venv and runs service
- Automatic virtual environment activation handled by shell script
- Created `WEEKEND_CRON_SETUP.md` with complete setup instructions
- Created `CRON_SETUP.txt` with crontab examples
- Service runs all 4 scripts in sequence:
  1. `main.py` - Data collection
  2. `src/data_quality_monitor.py` - Quality checks
  3. `src/combine_transf_csv_for_upload.py` - BigQuery upload
  4. `src/backfill_combined_csv_local.py` - Local DB upload

#### Service Script Refactor ✅
- Complete rewrite of `service.py` to use subprocess for running scripts
- Better error handling and logging
- Each script runs independently with full output capture
- Non-critical failures don't stop the pipeline
- Comprehensive logging to timestamped files

#### Simplified Storage Options ✅
- Removed GCS Parquet upload functionality
- Removed `STORAGE_MODE` configuration
- Removed `ENABLE_GCS`, `GCS_BUCKET_NAME`, `GCS_BUCKET_PATH` environment variables
- Streamlined to just BigQuery and local PostgreSQL options

### Removed Features

- **GCS Parquet Upload**: Removed GCS/Parquet support (never implemented)
- **Storage Mode**: Removed `STORAGE_MODE` configuration option
- **GCS Configuration**: Removed all GCS-related environment variables

### Updated Files

- `service.py` - Complete rewrite for subprocess-based execution
- `validate_config.py` - Removed GCS/Parquet configuration checks
- `GEMINI.md` - Updated to reflect current project state and weekend automation
- `CHANGELOG.md` - This file

### New Files

- `run_weekend_job.sh` - Cron job wrapper script with venv activation
- `CRON_SETUP.md` - Complete cron job setup guide

### Configuration Changes

Removed environment variables:
- `STORAGE_MODE` - No longer needed (use ENABLE_BIGQUERY directly)
- `ENABLE_GCS` - GCS Parquet upload removed
- `GCS_BUCKET_NAME` - GCS Parquet upload removed
- `GCS_BUCKET_PATH` - GCS Parquet upload removed

Existing environment variables (unchanged):
- `ENABLE_LOCAL_DB` - Enable/disable local PostgreSQL upload
- `ENABLE_BIGQUERY` - Enable/disable BigQuery upload
- `ENABLE_QUALITY_CHECKS` - Enable/disable quality monitoring
- `LOG_LEVEL` - Logging level (DEBUG, INFO, WARNING, ERROR)
- `BASE_FOLDER` - Base folder for data storage
- Database and BigQuery credentials

### Migration Guide from Version 2.0

If you were using GCS Parquet references:

1. Remove GCS configuration from `.env`:
   ```bash
   # Remove these lines if present:
   # ENABLE_GCS=true
   # STORAGE_MODE=parquet
   # GCS_BUCKET_NAME=your-bucket
   # GCS_BUCKET_PATH=data
   ```

2. Use BigQuery for cloud storage:
   ```bash
   ENABLE_BIGQUERY=true
   daily_datset_bq=your-project.dataset.daily_table
   intraday_dataset_bq=your-project.dataset.intraday_table
   ```

3. Set up weekend cron job:
   ```bash
   chmod +x /home/farq/projects/yfin_data_collect/run_weekend_job.sh
   crontab -e
   # Add: 0 2 * * 6 /home/farq/projects/yfin_data_collect/run_weekend_job.sh >> /home/farq/projects/yfin_data_collect/logs/cron_output.log 2>&1
   ```

---

## Version 2.0 - Service-Based Architecture (2025-01-XX)

### Major Changes

- **Removed Docker Setup**: Removed all Docker-related files
- **New Service Architecture**: Created `service.py` as the main orchestration script
- **Lightweight Design**: Optimized for small micro VMs without Docker overhead

### New Features

#### Complete Automated Workflow ✅
- Integrated local PostgreSQL database upload into the main workflow
- Service runs: Data Collection → Quality Checks → BigQuery Upload → Local DB Upload
- All steps are optional and controlled by environment variables

#### Data Quality Monitoring ✅
- New `data_quality_monitor.py` module for automated quality checks
- Detects missing values, duplicates, price inconsistencies, volume anomalies, outliers
- Generates visual candlestick charts with Plotly
- Creates HTML reports with statistics
- Reports saved to `logs/quality_reports/`

#### Enhanced Error Handling and Logging ✅
- Structured logging with different log levels
- Comprehensive error handling throughout the pipeline
- Errors in one step don't stop the entire pipeline
- Timestamped log files

#### Configuration and Environment Management ✅
- Environment-based configuration (no hardcoded values)
- `validate_config.py` script for configuration validation
- Support for optional features

### New Files

- `service.py` - Main service orchestration script
- `src/data_quality_monitor.py` - Data quality monitoring module
- `validate_config.py` - Configuration validation script

### Removed Files

- Docker-related files (Dockerfile, docker-compose.yml, etc.)

---

## Version 1.0 - Initial Release

Initial project setup with Docker-based architecture.

