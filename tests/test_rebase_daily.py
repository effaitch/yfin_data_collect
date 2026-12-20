"""YFIN-ADJUSTMENT-BASE-01: the one-off rebase plans replacements, inserts and kept days from stored vs fresh."""
import importlib.util
from pathlib import Path

import pandas as pd

_spec = importlib.util.spec_from_file_location("rebase_daily", Path(__file__).resolve().parents[1] / "src" / "rebase_daily.py")
rd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rd)


def _f(rows):
    df = pd.DataFrame(rows, columns=["timestamp", "Open", "High", "Low", "Close", "Volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.set_index("timestamp")


def test_plan_changes():
    stored = _f([("2026-11-17", 1, 1, 1, 100.0, 10), ("2026-11-18", 1, 1, 1, 101.0, 10), ("2026-11-19", 1, 1, 1, 102.000001, 10)])
    fresh = _f([("2026-11-18", 1, 1, 1, 100.5, 10), ("2026-11-19", 1, 1, 1, 102.0, 10), ("2026-11-20", 1, 1, 1, 103.0, 10)])
    replace, insert, only = rd.plan_changes(stored, fresh)
    assert [str(i)[:10] for i in replace.index] == ["2026-11-18"]     # re-based
    assert [str(i)[:10] for i in insert.index] == ["2026-11-20"]      # missing day
    assert only == 1                                                  # 11-17 kept, Yahoo dropped it


def test_a_missing_stored_close_counts_as_a_replacement():
    stored = _f([("2026-11-18", 1, 1, 1, float("nan"), 10)])
    fresh = _f([("2026-11-18", 1, 1, 1, 100.5, 10)])
    replace, insert, only = rd.plan_changes(stored, fresh)
    assert len(replace) == 1 and len(insert) == 0 and only == 0
