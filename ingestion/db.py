import os

from sqlalchemy import create_engine

from ingestion import config

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        connect_args = {}
        if os.getenv("DB_SSL", "").lower() in ("1", "true", "yes"):
            connect_args["ssl_context"] = True  # pg8000: use default SSL context
        _engine = create_engine(
            config.DATABASE_URL, connect_args=connect_args, pool_pre_ping=True
        )
    return _engine