import os
import pandas as pd
import yfinance as yf
from datetime import datetime, timezone
import logging
import json

# 1. Get the current date and time to create a unique filename
log_filename = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

# Ensure the logs directory exists
log_dir = "./logs"
os.makedirs(log_dir, exist_ok=True)

# 2. Construct the full path for the log file
log_filepath = os.path.join(log_dir, f"{log_filename}_data_handler.log")

# 3. Configure logging using the generated filename
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_filepath), # Use the variable here
        logging.StreamHandler()
    ]
)


# YFIN-ADJUSTMENT-BASE-01: a stored value that differs from the download by more than this relative amount is a
# re-based (or revised) value, not rounding. Yahoo serves about six significant figures.
REBASE_REL_TOL = 1e-5
_PRICE_COLS = ("Open", "High", "Low", "Close")


def restated_rows(master: pd.DataFrame, download: pd.DataFrame) -> pd.DataFrame:
    """The download's rows for days the master already holds whose prices or volume differ from the master.

    Both frames are indexed by date and hold complete rows (no missing close). Returns an empty frame when nothing
    differs.
    """
    common = master.index.intersection(download.index)
    if len(common) == 0:
        return download.iloc[0:0]
    m = master.loc[common]
    d = download.loc[common]
    differs = pd.Series(False, index=common)
    for col in _PRICE_COLS:
        if col in m.columns and col in d.columns:
            mv = pd.to_numeric(m[col], errors="coerce")
            dv = pd.to_numeric(d[col], errors="coerce")
            differs |= ((mv - dv).abs() > REBASE_REL_TOL * dv.abs()).fillna(False)
    if "Volume" in m.columns and "Volume" in d.columns:
        mv = pd.to_numeric(m["Volume"], errors="coerce")
        dv = pd.to_numeric(d["Volume"], errors="coerce")
        differs |= ((mv - dv).abs() > REBASE_REL_TOL * dv.abs().clip(lower=1.0)).fillna(False)
    return d.loc[differs[differs].index]


class DailyDataHandler:
    def __init__(self, tickers, base_folder):
        # Ensure tickers are upper case
        self.tickers = [ticker.upper() for ticker in tickers]
        self.base_folder = base_folder

        # Define folder paths
        self.fetched_folder = os.path.join(base_folder, "fetched_data")
        self.raw_folder = os.path.join(base_folder, "raw_daily")
        self.processed_folder = os.path.join(base_folder, "process_data")
        self.transf_folder = os.path.join(base_folder, "transf_data")

        # Create directories if they don't exist
        os.makedirs(self.fetched_folder, exist_ok=True)
        os.makedirs(self.raw_folder, exist_ok=True)
        os.makedirs(self.processed_folder, exist_ok=True)
        os.makedirs(self.transf_folder, exist_ok=True)

    def update_all(self):
        # Check if update is needed, then fetch and clean data
        if self.needs_update():
            self.fetch_daily_data()
            self.clean_fetched_data()
            self.check_new_date()
        else:
            logging.info("ℹ️ No update needed.")

    def needs_update(self):
        # Current time in UTC
        now = datetime.now(timezone.utc)
        needs_update_flag = False

        # Loop through each ticker to check the files
        for ticker in self.tickers:
            expected_filename = f"{ticker}_1d.parquet"
            path = os.path.join(self.transf_folder, expected_filename)

            # Check if file exists
            if not os.path.exists(path):
                logging.warning(f"⚠️ Missing file: {expected_filename}, update needed.")
                needs_update_flag = True
                continue

            try:
                # Read the Parquet file
                df = pd.read_parquet(path)
                if df.empty:
                    logging.warning(f"⚠️ Empty file detected: {expected_filename}, update needed.")
                    needs_update_flag = True
                    continue

                if 'Date' in df.columns:
                    df['Date'] = pd.to_datetime(df['Date']).dt.date
                    latest = df['Date'].max()
                else:
                    latest = df.index.max()
                    if isinstance(latest, datetime):
                        latest = latest.date()
                    elif isinstance(latest, pd.Timestamp):
                        latest = latest.date()

                if pd.isna(latest):
                    logging.warning(f"⚠️ No valid date in {expected_filename}, update needed.")
                    needs_update_flag = True
                    continue

                days_difference = (now.date() - latest).days
                if days_difference > 7:
                    logging.warning(f"⚠️ Data in {expected_filename} is older than 7 days, update needed.")
                    needs_update_flag = True

            except Exception as e:
                logging.error(f"❌ Error checking {expected_filename}: {e}")
                needs_update_flag = True

        if needs_update_flag:
            return True

        logging.info("✅ All daily files are fresh (within last 7 days).")
        return False

    def fetch_daily_data(self):
        # Fetch data for each ticker
        for ticker in self.tickers:
            path = os.path.join(self.fetched_folder, f"{ticker}_1d.parquet")
            logging.info(f"🔄 Fetching {ticker} daily data...")

            try:
                # Fetch the data with yfinance
                data = yf.download(ticker, interval="1d", period="max", auto_adjust=True)
                if data.empty:
                    logging.warning(f"⚠️ No data for {ticker} (1d)")
                    continue

                # Flatten MultiIndex columns if present
                if isinstance(data.columns, pd.MultiIndex):
                    data.columns = [col[0] for col in data.columns]

                data.reset_index(inplace=True)
                data.rename(columns={data.columns[0]: "Date"}, inplace=True)
                data.to_parquet(path, index=False)
                logging.info(f"✅ Raw daily data for {ticker} saved to: {path}")

            except Exception as e:
                logging.error(f"❌ Error fetching {ticker} (1d): {e}")

    def clean_fetched_data(self):
        # Dictionary to hold files with NaN values
        nan_files = {}

        # Loop through fetched data files
        for file in os.listdir(self.fetched_folder):
            if not file.endswith('.parquet') or "_1d" not in file:
                continue

            fetch_path = os.path.join(self.fetched_folder, file)
            raw_path = os.path.join(self.raw_folder, file)

            try:
                df = pd.read_parquet(fetch_path)

                if df.empty:
                    logging.warning(f"⚠️ Skipping empty file: {file}")
                    continue

                # If columns are MultiIndex (can happen if saved differently)
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = [col[0] for col in df.columns]

                # If first row is just tickers (legacy cleaning logic)
                ticker = file.split('_')[0]
                if df.iloc[0].astype(str).str.contains(ticker).any():
                    df = df.iloc[1:].reset_index(drop=True)

                # Ensure 'Date' is present
                if 'Date' not in df.columns:
                    # Check if it's the first column
                    if isinstance(df.index, pd.DatetimeIndex):
                         df.reset_index(inplace=True)
                         df.rename(columns={df.columns[0]: "Date"}, inplace=True)
                    else:
                        # Attempt to find it
                        possible_date_cols = [c for c in df.columns if 'Date' in str(c) or 'index' in str(c).lower()]
                        if possible_date_cols:
                            df.rename(columns={possible_date_cols[0]: "Date"}, inplace=True)
                        else:
                            logging.error(f"❌ Date column missing in {file}: {df.columns.tolist()}")
                            continue

                # Convert Date to datetime and drop NaN rows
                df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
                df.dropna(subset=['Date'], inplace=True)
                df['Date'] = df['Date'].dt.date
                df.set_index('Date', inplace=True)

                # Convert all columns to numeric
                for col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce')

                # Record files with NaN rows
                if df.isna().any().any():
                    nan_files[file] = df[df.isna().any(axis=1)]

                df.to_parquet(raw_path)
                logging.info(f"✅ Processed daily data saved to: {raw_path}")

            except Exception as e:
                logging.error(f"❌ Error processing {file}: {e}")

                # Record files with NaN rows
                if df.isna().any().any():
                    nan_files[file] = df[df.isna().any(axis=1)]

                df.to_parquet(raw_path)
                logging.info(f"✅ Processed daily data saved to: {raw_path}")

            except Exception as e:
                logging.error(f"❌ Error processing {file}: {e}")

        if nan_files:
            logging.warning("⚠️ Files with NaNs found:")
            for f, rows in nan_files.items():
                print(f"\n🔍 {f}\n{rows}")
        else:
            logging.info("✅ No missing daily data found.")

    def check_new_date(self):
        # Check for new date in raw data and update transformed files
        for file in os.listdir(self.raw_folder):
            if not file.endswith('.parquet') or "_1d" not in file:
                continue

            raw_path = os.path.join(self.raw_folder, file)
            transf_path = os.path.join(self.transf_folder, file)
            processed_path = os.path.join(self.processed_folder, file)

            try:
                raw_df = pd.read_parquet(raw_path)
                if 'Date' in raw_df.columns:
                    raw_df['Date'] = pd.to_datetime(raw_df['Date']).dt.date
                    raw_df.set_index('Date', inplace=True)
                else:
                    raw_df.index = pd.to_datetime(raw_df.index).date

                # If transformation file doesn't exist, create it
                if not os.path.exists(transf_path):
                    raw_df.to_parquet(transf_path)
                    logging.info(f"✅ New master daily file created: {transf_path}")
                    continue

                transf_df = pd.read_parquet(transf_path)
                if 'Date' in transf_df.columns:
                    transf_df['Date'] = pd.to_datetime(transf_df['Date']).dt.date
                    transf_df.set_index('Date', inplace=True)
                else:
                    transf_df.index = pd.to_datetime(transf_df.index).date

                # DATA-YFIN-FRIDAY-CLOSE-01: a row without a close is not a bar. Yahoo sometimes returns the
                # newest day with a volume and no prices; the master file kept that first version for good.
                # Such a row is not taken from the download, and one already in the master file is dropped
                # here so that the complete row replaces it.
                if 'Close' in raw_df.columns:
                    raw_df = raw_df[raw_df['Close'].notna()]
                if 'Close' in transf_df.columns:
                    transf_df = transf_df[transf_df['Close'].notna()]

                new_rows = raw_df.loc[~raw_df.index.isin(transf_df.index)]

                # YFIN-ADJUSTMENT-BASE-01: Yahoo's download is adjusted for dividends and splits back to the first
                # day, so after each one the whole history moves onto a new base. The master file used to keep the
                # first version of every complete row, leaving rows of different weeks on different bases (and an
                # unfinished bar stored on a run day for good). A stored day whose values differ from today's
                # download is now replaced by the download; the days Yahoo no longer returns are kept.
                restated = restated_rows(transf_df, raw_df)

                if not new_rows.empty or not restated.empty:
                    changed = pd.concat([new_rows, restated]).sort_index()
                    changed.to_parquet(processed_path)
                    if not new_rows.empty:
                        logging.info(f"✅ New daily data detected ({len(new_rows)} rows) saved to: {processed_path}")
                    if not restated.empty:
                        logging.info(f"🔁 {len(restated)} stored rows re-based by Yahoo in {file} "
                                     f"({restated.index.min()} → {restated.index.max()}); the download replaces them")

                    combined = pd.concat([raw_df, transf_df.loc[~transf_df.index.isin(raw_df.index)]])
                    combined = combined[~combined.index.duplicated(keep='first')]
                    combined.sort_index(inplace=True)
                    combined.to_parquet(transf_path)
                    logging.info(f"✅ Master daily file updated: {transf_path}")
                else:
                    logging.info(f"ℹ️ No new daily data found for {file}.")

            except Exception as e:
                logging.error(f"❌ Error comparing/appending for {file}: {e}")


# Example Usage
if __name__ == "__main__":
    # Get the absolute path to ticker.json
    ticker_json_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "../ticker.json"))
    with open(ticker_json_path, "r") as f:
        ticker_dict = json.load(f)
    tickers = []
    for key in ticker_dict:
        tickers.extend(ticker_dict[key])

    base_folder = "./all_ohclv_data"
    handler = DailyDataHandler(tickers, base_folder)
    handler.update_all()