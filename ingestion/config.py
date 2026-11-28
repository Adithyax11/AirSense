import os
from dotenv import load_dotenv

load_dotenv()

OPENAQ_API_KEY = os.getenv("OPENAQ_API_KEY", "")
OWM_API_KEY = os.getenv("OWM_API_KEY", "")

PG = {
    "user": os.getenv("POSTGRES_USER", "airsense"),
    "password": os.getenv("POSTGRES_PASSWORD", "airsense"),
    "db": os.getenv("POSTGRES_DB", "airsense"),
    "host": os.getenv("POSTGRES_HOST", "localhost"),
    "port": os.getenv("POSTGRES_PORT", "5432"),
}

DATABASE_URL = os.getenv("DATABASE_URL") or (
    f"postgresql+pg8000://{PG['user']}:{PG['password']}"
    f"@{PG['host']}:{PG['port']}/{PG['db']}"
)
