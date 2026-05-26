import datetime

try:
    from lunarcalendar import Converter, Solar
    _HAS_LUNAR = True
except ImportError:
    _HAS_LUNAR = False


def to_lunar_month(date: datetime.date) -> int:
    """Return the lunar (음력) month number for a given solar date.

    Falls back to solar month if lunarcalendar is not installed.
    """
    if not _HAS_LUNAR:
        return date.month
    try:
        solar = Solar(date.year, date.month, date.day)
        lunar = Converter.Solar2Lunar(solar)
        return lunar.month
    except Exception:
        return date.month


def lunar_month_label(month: int) -> str:
    return f"음력 {month}월"
