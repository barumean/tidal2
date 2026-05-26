import numpy as np
import pandas as pd

from .config import OUTLIER_MIN, OUTLIER_MAX
from .lunar_utils import to_lunar_month


def clean_tide(df: pd.DataFrame) -> pd.DataFrame:
    """Remove sensor errors; preserve 0 cm as a valid tidal value."""
    df = df.copy()
    if "bscTdlvHgt" not in df.columns:
        return df
    col = pd.to_numeric(df["bscTdlvHgt"], errors="coerce")
    # Mask only true outliers and NaN; 0 is valid (datum level)
    col = col.where((col >= OUTLIER_MIN) & (col <= OUTLIER_MAX))
    df["bscTdlvHgt"] = col
    return df


def hours_above_threshold(
    df: pd.DataFrame,
    threshold: float,
    interval_min: int = 1,
) -> dict:
    """Compute annual and monthly hours where bscTdlvHgt >= threshold.

    interval_min: minutes represented by each record (default 1).
    """
    df = df.dropna(subset=["bscTdlvHgt", "obsrvnDt"]).copy()
    if df.empty:
        return _empty_result()

    minutes_per_record = interval_min
    valid_minutes = len(df) * minutes_per_record
    valid_hours = valid_minutes / 60.0

    above = df[df["bscTdlvHgt"] >= threshold].copy()
    total_minutes = len(above) * minutes_per_record
    total_hours = total_minutes / 60.0
    annual_pct = (total_hours / valid_hours * 100) if valid_hours > 0 else 0.0

    # Solar monthly breakdown
    df["_month_solar"] = df["obsrvnDt"].dt.month
    above["_month_solar"] = above["obsrvnDt"].dt.month
    monthly_solar = {
        m: len(above[above["_month_solar"] == m]) * minutes_per_record / 60.0
        for m in range(1, 13)
    }

    # Lunar monthly breakdown
    df["_month_lunar"] = df["obsrvnDt"].dt.date.apply(to_lunar_month)
    above["_month_lunar"] = above["obsrvnDt"].dt.date.apply(to_lunar_month)
    monthly_lunar = {
        m: len(above[above["_month_lunar"] == m]) * minutes_per_record / 60.0
        for m in range(1, 13)
    }

    # Continuous streak analysis
    flag = (df["bscTdlvHgt"] >= threshold).astype(int).values
    longest_streak_minutes = 0
    event_count = 0
    current_streak = 0
    in_event = False
    for f in flag:
        if f:
            current_streak += minutes_per_record
            if not in_event:
                event_count += 1
                in_event = True
            if current_streak > longest_streak_minutes:
                longest_streak_minutes = current_streak
        else:
            current_streak = 0
            in_event = False

    return {
        "total_hours": round(total_hours, 2),
        "annual_pct": round(annual_pct, 2),
        "monthly_solar": {k: round(v, 2) for k, v in monthly_solar.items()},
        "monthly_lunar": {k: round(v, 2) for k, v in monthly_lunar.items()},
        "longest_streak_hours": round(longest_streak_minutes / 60.0, 2),
        "event_count": event_count,
        "valid_hours": round(valid_hours, 2),
        "missing_pct": round((1 - valid_hours / (365 * 24)) * 100, 1),
    }


def _empty_result() -> dict:
    return {
        "total_hours": 0.0,
        "annual_pct": 0.0,
        "monthly_solar": {m: 0.0 for m in range(1, 13)},
        "monthly_lunar": {m: 0.0 for m in range(1, 13)},
        "longest_streak_hours": 0.0,
        "event_count": 0,
        "valid_hours": 0.0,
        "missing_pct": 100.0,
    }


def overview_table(df: pd.DataFrame, step: int = 100) -> pd.DataFrame:
    """Build a table of annual hours above threshold for each step-cm increment."""
    df_clean = clean_tide(df).dropna(subset=["bscTdlvHgt"])
    if df_clean.empty:
        return pd.DataFrame(columns=["임계값(cm)", "연간 초과시간(h)", "비율(%)"])

    max_tide = int(df_clean["bscTdlvHgt"].max())
    thresholds = list(range(0, max_tide + step, step))

    valid_hours = len(df_clean) / 60.0  # 1-min records

    rows = []
    for t in thresholds:
        count = (df_clean["bscTdlvHgt"] >= t).sum()
        hours = count / 60.0
        pct = hours / valid_hours * 100 if valid_hours > 0 else 0
        rows.append({
            "임계값(cm)": t,
            "연간 초과시간(h)": round(hours, 1),
            "비율(%)": round(pct, 1),
        })

    return pd.DataFrame(rows)


def monthly_climatology(df: pd.DataFrame, lunar: bool = True) -> pd.DataFrame:
    """Monthly mean/max/min tide, grouped by lunar or solar month."""
    df_clean = clean_tide(df).dropna(subset=["bscTdlvHgt", "obsrvnDt"])
    if df_clean.empty:
        return pd.DataFrame()

    if lunar:
        df_clean["_month"] = df_clean["obsrvnDt"].dt.date.apply(to_lunar_month)
        label = "음력 월"
    else:
        df_clean["_month"] = df_clean["obsrvnDt"].dt.month
        label = "월"

    stats = (
        df_clean.groupby("_month")["bscTdlvHgt"]
        .agg(평균조위="mean", 최고조위="max", 최저조위="min")
        .round(1)
        .reset_index()
        .rename(columns={"_month": label})
    )
    return stats
