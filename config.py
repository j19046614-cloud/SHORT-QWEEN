"""Ajustes. Todo se cambia con variables de entorno (Railway → Variables)."""
import os


def num(name, default):
    return float(os.getenv(name) or default)


TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
EXCHANGES = [e.strip() for e in os.getenv("EXCHANGES", "mexc,bingx").lower().split(",") if e.strip()]
MODE = os.getenv("MODE", "all").lower()  # all, long o short
DB_PATH = os.getenv("DB_PATH", "ciclo.db")
PORT = int(num("PORT", 8080))

# Radar (largos)
RADAR_SECONDS = num("RADAR_SECONDS", 20)
TRIGGER_PCT = num("TRIGGER_PCT", 3)
MAX_MOVE_PCT = num("MAX_MOVE_PCT", 15)
MAX_CHANGE24 = num("MAX_CHANGE24", 40)
MIN_SCORE = num("MIN_SCORE", 70)
MIN_VOL24_LONG = num("MIN_VOL24_LONG", 500_000)
MAX_VOL24_LONG = num("MAX_VOL24_LONG", 100_000_000)
MIN_BURST_USDT = num("MIN_BURST_USDT", 30_000)
MIN_DEPTH_USDT = num("MIN_DEPTH_USDT", 5_000)
MAX_SPREAD_PCT = num("MAX_SPREAD_PCT", 1)
LONG_HOURS = num("LONG_HOURS", 24)

# Acumulación
SCAN_MINUTES = num("SCAN_MINUTES", 10)
HUNT_MIN_SCORE = num("HUNT_MIN_SCORE", 70)
HUNT_BATCH = int(num("HUNT_BATCH", 150))

# Parabolic short
MIN_VOL24 = num("MIN_VOL24", 5_000_000)
LARGE_VOL = num("LARGE_VOL", 100_000_000)
GAIN_LARGE = num("GAIN_LARGE", 60)
GAIN_SMALL = num("GAIN_SMALL", 150)
LOOKBACK = int(num("LOOKBACK", 10))
MIN_UP_DAYS = int(num("MIN_UP_DAYS", 3))
MIN_EXT = num("MIN_EXT", 40)
MIN_STOP_PCT = num("MIN_STOP_PCT", 1.5)
MAX_STOP_PCT = num("MAX_STOP_PCT", 12)
MIN_RR = num("MIN_RR", 3)
FUNDING_BLOCK = num("FUNDING_BLOCK", 0.1)
MAX_FUT_SPOT = num("MAX_FUT_SPOT", 10)

# Riesgo
CAPITAL_USDT = num("CAPITAL_USDT", 0)
RISK_PCT = num("RISK_PCT", 0.5)
MAX_POSITION_PCT = num("MAX_POSITION_PCT", 20)
MAX_OPEN = int(num("MAX_OPEN", 6))
MAX_ATTEMPTS = int(num("MAX_ATTEMPTS", 2))
DAILY_LOSS_R = num("DAILY_LOSS_R", 3)
MAX_DAYS = num("MAX_DAYS", 5)
FEE_PCT = num("FEE_PCT", 0.06)
