import os


def _b(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "si", "sí")


def _f(name, default):
    return float(os.getenv(name, default))


def _i(name, default):
    return int(float(os.getenv(name, default)))


class Config:
    # --- Telegram (obligatorio) ---
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    # --- Mercado ---
    exchanges = [e.strip().lower() for e in os.getenv("EXCHANGES", "bingx,mexc").split(",") if e.strip()]
    timeframe = os.getenv("TIMEFRAME", "15m")
    candles = _i("CANDLES", 200)
    top_n = _i("TOP_N", 150)
    min_vol = _f("MIN_VOL", 5_000_000)            # volumen mínimo 24h en USDT
    concurrency = _i("CONCURRENCY", 8)            # si ves errores 429, baja a 4

    # --- Señales ---
    min_short_score = _f("MIN_SHORT_SCORE", 6.0)
    rr1 = _f("RR1", 2.0)
    rr2 = _f("RR2", 3.5)
    min_risk_pct = _f("MIN_RISK_PCT", 0.4)        # SL mínimo en % del precio (si es menor, las comisiones se comen el R)
    max_risk_pct = _f("MAX_RISK_PCT", 3.0)        # SL máximo en % del precio
    sl_buf = _f("SL_ATR_BUFFER", 0.25)            # colchón sobre la zona, en ATR (lo ajusta el régimen)
    cooldown_min = _i("COOLDOWN_MIN", 240)        # no repetir señal del mismo par
    max_per_cycle = _i("MAX_PER_CYCLE", 3)        # tope de señales por ciclo (las alts se mueven juntas)

    # --- Zonas / confluencias ---
    ob_len = _i("OB_LOOKBACK", 7)
    ob_keep = _i("OB_KEEP", 4)
    ob_pos = os.getenv("OB_POSITION", "Preciso")
    pd_len = _i("PD_LEN", 60)
    vol_mult = _f("VOL_MULT", 1.5)
    sweep_look = _i("SWEEP_LOOK", 20)
    liq_look = _i("LIQ_LOOK", 60)
    funding_extreme = _f("FUNDING_EXTREME", 0.0002)

    # --- Aprendizaje y seguimiento ---
    adaptive = _b("ADAPTIVE", True)               # Thompson Sampling; con pocas señales es ruidoso → ADAPTIVE=false lo apaga
    stats_hours = _f("STATS_HOURS", 6)
    track_candles = _i("TRACK_CANDLES", 96)       # velas que se sigue cada señal (96 x 15m = 24 h)

    data_dir = os.getenv("DATA_DIR", "./data")    # en Railway: Volume en /data y DATA_DIR=/data


cfg = Config()
