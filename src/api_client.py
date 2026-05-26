import time
import datetime
import logging
from pathlib import Path
from typing import Callable, Optional

import requests
import pandas as pd

from .config import BASE_URL, INTERVAL_MIN, CACHE_DIR

logger = logging.getLogger(__name__)

_SESSION = requests.Session()


def _parse_response(data: dict) -> list[dict]:
    """Extract record list from API response envelope."""
    try:
        body = data.get("response", {}).get("body", {})
        items = body.get("items", {})
        if not items:
            return []
        raw = items.get("item", [])
        if isinstance(raw, dict):
            raw = [raw]
        return raw
    except Exception:
        return []


def _error_code(data: dict) -> str:
    try:
        return str(data.get("response", {}).get("header", {}).get("resultCode", ""))
    except Exception:
        return ""


def fetch_day(obs_code: str, date: datetime.date, api_key: str) -> list[dict]:
    """Fetch 1-minute interval tidal data for a single date.

    Returns empty list when the station has no data for that date.
    Raises RuntimeError on unrecoverable API errors.
    """
    params = {
        "serviceKey": api_key,
        "obsCode": obs_code,
        "reqDate": date.strftime("%Y%m%d"),
        "min": str(INTERVAL_MIN),
        "type": "json",
        "numOfRows": "1500",
    }

    for attempt in range(4):
        try:
            resp = _SESSION.get(BASE_URL, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            if attempt == 3:
                raise RuntimeError(f"Network error after 4 attempts: {exc}") from exc
            time.sleep(2 ** attempt)
            continue

        code = _error_code(data)
        if code == "0":
            return _parse_response(data)
        if code == "3":
            return []
        if code == "22":
            wait = 2 ** attempt
            logger.warning("Rate limit hit, waiting %ds (attempt %d)", wait, attempt + 1)
            time.sleep(wait)
            continue
        raise RuntimeError(f"API error code {code} for {obs_code} {date}")

    raise RuntimeError(f"Rate limit persisted after 4 attempts for {obs_code} {date}")


def _cache_path(obs_code: str, year: int, month: int) -> Path:
    return CACHE_DIR / obs_code / str(year) / f"{year}{month:02d}.parquet"


def _load_cache(path: Path) -> Optional[pd.DataFrame]:
    if path.exists() and path.stat().st_size > 0:
        return pd.read_parquet(path)
    return None


def _save_cache(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def fetch_year(
    obs_code: str,
    year: int,
    api_key: str,
    cache_dir: Optional[Path] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> pd.DataFrame:
    """Fetch a full year of 1-minute tidal data for obs_code.

    Uses monthly Parquet cache. The current month is always re-fetched.
    progress_cb(completed_days, total_days) is called after each day.
    """
    if cache_dir is not None:
        global CACHE_DIR
        from . import config as _cfg
        _cfg.CACHE_DIR = cache_dir

    today = datetime.date.today()
    start = datetime.date(year, 1, 1)
    end = datetime.date(year, 12, 31)
    if end > today:
        end = today

    all_days = [start + datetime.timedelta(days=i) for i in range((end - start).days + 1)]
    total = len(all_days)

    records: list[dict] = []
    completed = 0

    # Group days by month
    from itertools import groupby
    for month, day_iter in groupby(all_days, key=lambda d: d.month):
        days_in_month = list(day_iter)
        is_current_month = (year == today.year and month == today.month)
        path = _cache_path(obs_code, year, month)

        if not is_current_month and path.exists() and path.stat().st_size > 0:
            cached = pd.read_parquet(path)
            records.append(cached)
            completed += len(days_in_month)
            if progress_cb:
                progress_cb(completed, total)
            continue

        month_records: list[dict] = []
        for day in days_in_month:
            try:
                day_data = fetch_day(obs_code, day, api_key)
                month_records.extend(day_data)
            except RuntimeError as exc:
                logger.warning("Skipping %s: %s", day, exc)
            time.sleep(0.1)
            completed += 1
            if progress_cb:
                progress_cb(completed, total)

        if month_records:
            df_month = pd.DataFrame(month_records)
            _save_cache(df_month, path)
            records.append(df_month)

    if not records:
        return pd.DataFrame(columns=["obsrvnDt", "bscTdlvHgt"])

    df = pd.concat(records, ignore_index=True)

    if "obsrvnDt" in df.columns:
        df["obsrvnDt"] = pd.to_datetime(df["obsrvnDt"], errors="coerce")
        df = df.sort_values("obsrvnDt").reset_index(drop=True)

    if "bscTdlvHgt" in df.columns:
        df["bscTdlvHgt"] = pd.to_numeric(df["bscTdlvHgt"], errors="coerce")

    return df
