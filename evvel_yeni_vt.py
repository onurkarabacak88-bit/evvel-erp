"""🗄️ EVVEL YENİ · VERİTABANI (adım 185) — tek bağlantı kapısı. Eski database.py'nin yerine sıfırdan yazıldı (sahip 23 Ara: "yeni Evvel
eskiyi kullanmasın"). `db()` = işlem (başarıda commit, hatada rollback) · `savepoint()` = yutulacak hatanın işlemi zehirlememesi."""
import logging
import os
import re
import threading
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
import psycopg2.pool

log = logging.getLogger(__name__)
_havuz = None
_kilit = threading.Lock()


def _sayi(ad: str, varsayilan: int) -> int:
    try:
        return int(os.environ.get(ad) or varsayilan)
    except ValueError:
        return varsayilan


def _baglan():
    global _havuz
    if _havuz is None:
        with _kilit:
            if _havuz is None:
                adres = (os.environ.get("DATABASE_URL") or "").strip()
                if not adres:
                    raise RuntimeError("DATABASE_URL tanımlı değil (Railway › Variables)")
                if adres.startswith("postgres://"):
                    adres = "postgresql://" + adres[len("postgres://"):]
                _havuz = psycopg2.pool.ThreadedConnectionPool(
                    minconn=2, maxconn=_sayi("PG_MAX_CONN", 32), dsn=adres, cursor_factory=psycopg2.extras.RealDictCursor,
                    connect_timeout=max(3, min(_sayi("PG_CONNECT_TIMEOUT", 15), 120)))
    return _havuz


def _al(havuz):
    """Havuzdan ÇALIŞAN bağlantı: veritabanı yeniden başladıysa havuzdaki ölü bağlantılar atılır, yenisi açılır."""
    for deneme in range(_sayi("PG_MAX_CONN", 32) + 1):
        conn = havuz.getconn()
        try:
            with conn.cursor() as c:
                c.execute("SET TIME ZONE 'Europe/Istanbul'")   # CURRENT_DATE / NOW() Türkiye saatiyle
                c.execute("SET statement_timeout = %s", (max(0, _sayi("PG_STATEMENT_TIMEOUT_MS", 55000)),))
            return conn
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            havuz.putconn(conn, close=True)
            if deneme >= 32:
                raise
        except Exception:
            havuz.putconn(conn, close=True)
            raise
    raise psycopg2.OperationalError("veritabanına bağlanılamadı")


@contextmanager
def db():
    """`with db() as (conn, cur):` — blok başarılı biterse commit, hata çıkarsa rollback; bağlantı havuza döner."""
    havuz = _baglan()
    conn = _al(havuz)
    try:
        cur = conn.cursor()
        try:
            yield conn, cur
            conn.commit()
        finally:
            cur.close()
    except BaseException:
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — bağlantı kopmuş: asıl hata aşağıda çıkar
            log.warning("rollback yapılamadı — bağlantı kopmuş")
        raise
    finally:
        havuz.putconn(conn, close=bool(conn.closed))


@contextmanager
def savepoint(cur, ad: str = "sp"):
    """Postgres'te patlayan komut bütün işlemi bozar. Hata YUTULACAKSA bile komut savepoint içinde çalışır; patlarsa yalnız o blok geri
    alınır, işlem kullanılabilir kalır. Ad SQL'e gömüldüğü için harf / rakam / alt çizgiye daraltılır."""
    a = re.sub(r"[^a-zA-Z0-9_]", "", str(ad or "sp"))[:40] or "sp"
    cur.execute(f"SAVEPOINT {a}")
    try:
        yield
    except Exception:
        try:
            cur.execute(f"ROLLBACK TO SAVEPOINT {a}")
            cur.execute(f"RELEASE SAVEPOINT {a}")
        except Exception:  # noqa: BLE001 — bağlantı gitmişse yapacak bir şey yok, asıl hata çıkar
            pass
        raise
    cur.execute(f"RELEASE SAVEPOINT {a}")


def saglik() -> bool:
    """/saglik — veritabanı cevap veriyor mu."""
    with db() as (_c, cur):
        cur.execute("SELECT 1")
        return cur.fetchone() is not None
