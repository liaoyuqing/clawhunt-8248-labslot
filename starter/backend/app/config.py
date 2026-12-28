import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://labslot:demo@db:5432/labslot")
WAITLIST_OFFER_TTL_SECONDS = int(os.environ.get("WAITLIST_OFFER_TTL_SECONDS", "900"))
SESSION_TTL_HOURS = int(os.environ.get("LABSLOT_SESSION_TTL_HOURS", "168"))
STATIC_DIR = os.environ.get("LABSLOT_STATIC_DIR", "")
