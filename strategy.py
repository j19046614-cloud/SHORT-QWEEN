"""Parabolic short (Qullamaggie) y gestión de operaciones. Funciones puras:
las usan igual el bot en vivo y el backtest.
Velas en formato ccxt: [ms, open, high, low, close, volumen]."""
from statistics import mean

import config as cfg

DAY, M5 = 86_400_000, 300_000


def setup(days, unit=1.0):
    """¿Está en parabólica? La última vela diaria es la de hoy (en curso)."""
    if len(days) < 25:
        return None
    done, today = days[:-1], days[-1]
    window = days[-cfg.LOOKBACK:]
    top = max(range(len(window)), key=lambda i: window[i][2])
    peak = window[top][2]
    gain = (peak / min(c[3] for c in window[:top + 1]) - 1) * 100
    usd = mean(c[5] * c[4] * unit for c in done[-3:])
    if gain < (cfg.GAIN_LARGE if usd >= cfg.LARGE_VOL else cfg.GAIN_SMALL):
        return None
    streak = 1 if today[2] > done[-1][2] else 0
    for prev, c in zip(reversed(done[:-1]), reversed(done)):
        if c[4] <= prev[4]:
            break
        streak += 1
    sma10 = mean(c[4] for c in done[-10:])
    sma20 = mean(c[4] for c in done[-20:])
    if streak < cfg.MIN_UP_DAYS or peak < sma20 * (1 + cfg.MIN_EXT / 100):
        return None
    normal = mean(c[5] for c in done[-23:-3]) or 1
    return {"gain": gain, "streak": streak, "sma10": sma10, "sma20": sma20,
            "climax": max(c[5] for c in days[-3:]) / normal}


def with_today(days, candles):
    """Reconstruye la vela diaria en curso con las velas de 5 min."""
    last, start = candles[-1][0], days[-1][0]
    while last >= start + DAY:  # datos diarios guardados de antes
        start += DAY
    while last < start:         # el día acaba de abrir y aún no hay vela cerrada
        start -= DAY
    part = [c for c in candles if c[0] >= start]
    today = [start, part[0][1], max(c[2] for c in part), min(c[3] for c in part),
             part[-1][4], sum(c[5] for c in part)]
    return [d for d in days if d[0] < start] + [today]


def vwap(candles):
    volume = sum(c[5] for c in candles)
    if not volume:
        return candles[-1][4]
    return sum((c[2] + c[3] + c[4]) / 3 * c[5] for c in candles) / volume


def trigger(candles, info, day_start):
    """La grieta, sobre velas de 5 min YA CERRADAS. None = todavía no shortear."""
    today = [c for c in candles if c[0] >= day_start]
    if len(candles) < 60 or len(today) < 6:
        return None
    last, prev = candles[-1], candles[-2]
    recent = candles[-288:]
    top = max(range(len(recent)), key=lambda i: recent[i][2])
    high, since = recent[top][2], recent[top + 1:]
    price, line = last[4], vwap(today)
    if len(since) < 3 or price >= line or price <= info["sma10"] * 1.15:
        return None

    bounced = any(c[4] < line * 0.99 for c in since[-24:-1])
    if bounced and price < last[1] and last[2] >= line * 0.997:
        kind, stop = "fallo en VWAP", max(last[2], line) * 1.005
    else:
        before = recent[max(0, top - 12):top]
        floor = min((c[3] for c in before), default=0)
        if not price < floor <= prev[4]:
            return None
        kind, stop = "rotura de estructura", high * 1.005

    stop = max(stop, price * (1 + cfg.MIN_STOP_PCT / 100))
    if stop > price * (1 + cfg.MAX_STOP_PCT / 100):
        return None  # stop demasiado lejos
    if price - info["sma20"] < cfg.MIN_RR * (stop - price):
        return None  # no hay recorrido suficiente
    return {"kind": kind, "entry": price, "stop": stop, "candle": last[0]}


def open_trade(sig, info):
    """Operación en corto a partir de la grieta."""
    entry, risk = sig["entry"], sig["stop"] - sig["entry"]
    tp1 = min(info["sma10"], entry - 2 * risk)
    return {"side": "short", "entry": entry, "stop0": sig["stop"], "stop": sig["stop"], "tp1": tp1,
            "tp2": min(info["sma20"], tp1 - risk), "half": False, "r": 0.0, "tf": "5m",
            "max_ms": cfg.MAX_DAYS * DAY, "opened": sig["candle"] + M5, "last": sig["candle"],
            "status": "open"}


def open_long(price, stop, tp1, tp2, candle):
    """Operación en largo a partir de un pump que arranca."""
    return {"side": "long", "entry": price, "stop0": stop, "stop": stop, "tp1": tp1, "tp2": tp2,
            "half": False, "r": 0.0, "tf": "1m", "max_ms": cfg.LONG_HOURS * 3_600_000,
            "opened": candle + 60_000, "last": candle, "status": "open"}


def step(t, candle):
    """Aplica una vela a una operación abierta (larga o corta) y devuelve los avisos.
    Si en la misma vela caben stop y objetivo, cuenta el stop (lo prudente)."""
    ts, o, high, low, close = candle[:5]
    way = 1 if t["side"] == "long" else -1
    entry, risk = t["entry"], abs(t["entry"] - t["stop0"])

    def gain(price):  # resultado en R
        return way * (price - entry) / risk

    worst, best = (low, high) if way == 1 else (high, low)
    events = []
    t["last"] = ts

    def finish(price, why):
        size = 0.5 if t["half"] else 1.0
        t["r"] += size * gain(price) - 2 * cfg.FEE_PCT / 100 * entry / risk
        t["status"] = why
        return events + [why]

    if gain(worst) <= gain(t["stop"]):
        price = min(o, t["stop"]) if way == 1 else max(o, t["stop"])  # hueco
        return finish(price, "stop" if gain(t["stop"]) < 0 else "breakeven")
    if gain(t["stop"]) < 0 and gain(best) >= 2:
        t["stop"] = entry
        events.append("be")
    if not t["half"] and gain(best) >= gain(t["tp1"]):
        t["r"] += 0.5 * gain(t["tp1"])
        t["half"] = True
        if gain(t["stop"]) < 0:
            t["stop"] = entry
        events.append("tp1")
    if t["half"] and gain(best) >= gain(t["tp2"]):
        return finish(t["tp2"], "tp2")
    if ts - t["opened"] >= t["max_ms"]:
        return finish(close, "tiempo")
    return events


def position_size(entry, stop, ratio=None):
    """USDT de posición para perder solo RISK_PCT del capital si salta el stop."""
    if not cfg.CAPITAL_USDT:
        return None
    size = cfg.CAPITAL_USDT * cfg.RISK_PCT / 100 / (abs(stop - entry) / entry)
    size = min(size, cfg.CAPITAL_USDT * cfg.MAX_POSITION_PCT / 100)
    return size / 2 if ratio and ratio >= cfg.MAX_FUT_SPOT else size


def grade(info, funding, ratio, btc_change, sig):
    points = sum([
        info["climax"] >= 3,
        info["streak"] >= 4,
        funding is not None and funding >= 0.0005,  # largos amontonados
        ratio is not None and ratio < cfg.MAX_FUT_SPOT,
        btc_change <= 0,
        sig["entry"] - info["sma20"] >= 5 * (sig["stop"] - sig["entry"]),
    ])
    return "A+" if points >= 4 else "B" if points >= 2 else "C"
