"""🕐 EVVEL YENİ · TÜRKİYE SAATİ (adım 185) — sunucunun saat diliminden bağımsız. İş günü gece 02:00'de döner (kapanış ertesi gün 02:00'ye dek)."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TR_TZ = ZoneInfo("Europe/Istanbul")
IS_GUNU_DONUS_SAATI = 2


def dt_now_tr() -> datetime:
    return datetime.now(timezone.utc).astimezone(TR_TZ)


def bugun_tr() -> date:
    return dt_now_tr().date()


def is_gunu_tr() -> date:
    n = dt_now_tr()
    return (n - timedelta(days=1)).date() if n.hour < IS_GUNU_DONUS_SAATI else n.date()
