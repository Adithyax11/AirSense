"""Sanity check: DB reachable + both API keys work."""
import sys

import requests
from sqlalchemy import text

from ingestion import config
from ingestion.db import get_engine


def check_db() -> bool:
    try:
        with get_engine().connect() as c:
            v = c.execute(text("select version()")).scalar()
        print(f"[ok]   postgres: {v.split(',')[0]}")
        return True
    except Exception as e:
        print(f"[FAIL] postgres: {e}")
        return False


def check_openaq() -> bool:
    if not config.OPENAQ_API_KEY:
        print("[FAIL] openaq: OPENAQ_API_KEY not set")
        return False
    r = requests.get(
        "https://api.openaq.org/v3/locations",
        headers={"X-API-Key": config.OPENAQ_API_KEY},
        params={"limit": 1},
        timeout=15,
    )
    ok = r.status_code == 200
    print(f"[{'ok' if ok else 'FAIL'}]   openaq: HTTP {r.status_code}")
    return ok


def check_owm() -> bool:
    if not config.OWM_API_KEY:
        print("[FAIL] openweathermap: OWM_API_KEY not set")
        return False
    r = requests.get(
        "https://api.openweathermap.org/data/2.5/weather",
        params={"q": "Delhi,IN", "appid": config.OWM_API_KEY},
        timeout=15,
    )
    ok = r.status_code == 200
    print(f"[{'ok' if ok else 'FAIL'}]   openweathermap: HTTP {r.status_code}"
          + ("  (new keys can take ~2h to activate)" if r.status_code == 401 else ""))
    return ok


if __name__ == "__main__":
    results = [check_db(), check_openaq(), check_owm()]
    sys.exit(0 if all(results) else 1)