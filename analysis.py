"""Puntuación de oportunidades (funciones puras, sin internet).
Velas en formato ccxt: [timestamp, open, high, low, close, volumen]."""
from statistics import mean, median, pstdev

import config as cfg


def clip(x):
    return max(0.0, min(1.0, x))


def ema(values, n):
    k, out = 2 / (n + 1), values[0]
    for v in values[1:]:
        out += k * (v - out)
    return out


def bandwidths(closes, n=20):
    """Anchura de las bandas de Bollinger en cada vela (mide la compresión)."""
    out = []
    for i in range(n, len(closes) + 1):
        window = closes[i - n:i]
        m = mean(window)
        out.append(4 * pstdev(window) / m if m else 0)
    return out


def book_metrics(book):
    """(spread %, USDT en compras a -2 %, USDT en ventas a +2 %)."""
    bids, asks = book.get("bids") or [], book.get("asks") or []
    if not bids or not asks:
        return 100.0, 0.0, 0.0
    bid, ask = max(b[0] for b in bids), min(a[0] for a in asks)
    mid = (bid + ask) / 2
    bid_usd = sum(b[0] * b[1] for b in bids if b[0] >= mid * 0.98)
    ask_usd = sum(a[0] * a[1] for a in asks if a[0] <= mid * 1.02)
    return (ask - bid) / mid * 100, bid_usd, ask_usd


def buy_ratio(trades, window_ms=300_000):
    """Parte del dinero de los últimos 5 min que entra comprando a mercado."""
    if not trades:
        return None
    last = max(t["timestamp"] for t in trades)
    recent = [t for t in trades if t["timestamp"] >= last - window_ms]
    money = [(t["side"], t.get("cost") or t["price"] * t["amount"]) for t in recent]
    total = sum(v for _, v in money)
    if len(recent) < 15 or not total:
        return None
    return sum(v for side, v in money if side == "buy") / total


def levels(price, candles, lookback=15):
    """Stop bajo el último mínimo (riesgo 2-8 %) y objetivos a 1,5R y 3R."""
    swing = min(c[3] for c in candles[-lookback:])
    stop = min(max(swing, price * 0.92), price * 0.98)
    risk = price - stop
    return stop, price + 1.5 * risk, price + 3 * risk


def score_pump(candles, book, trades, cross=False, watched=False, risk_off=False):
    """Bot 1. Devuelve (puntos, motivos), o None si no hay dinero real para operar."""
    if len(candles) < 30:
        return None
    price = candles[-1][4]
    volume = [c[5] * c[4] for c in candles]
    burst, past = sum(volume[-3:]), volume[:-3]
    rvol = burst / (3 * max(median(past), mean(past) * 0.5, 1))
    spread, bids, asks = book_metrics(book)
    if burst < cfg.MIN_BURST_USDT or bids < cfg.MIN_DEPTH_USDT:
        return None

    score = clip((rvol - 1) / 5) * 30
    reasons = [f"Volumen {rvol:.1f}x lo normal ({burst / 1000:.0f}k en 3 min)"]
    ratio = buy_ratio(trades)
    if ratio is not None:
        score += clip((ratio - 0.5) / 0.2) * 25
        reasons.append(f"Compras agresivas {ratio:.0%}")
    if price > max(c[2] for c in candles[-63:-3]):
        score += 20
        reasons.append("Rompe el máximo de la última hora")
    score += clip((bids / (bids + asks) - 0.45) / 0.25) * 15
    if cross:
        score += 10
        reasons.append("Sube también en el otro exchange")
    if watched:
        score += 10
        reasons.append("El Cazador ya lo tenía en acumulación")

    if spread > cfg.MAX_SPREAD_PCT:
        score -= 15
        reasons.append(f"⚠️ Spread alto {spread:.1f}%")
    _, _, high, low, close, _ = candles[-1]
    if high > low and (high - low) / close > 0.02 and (high - close) / (high - low) > 0.6:
        score -= 10
        reasons.append("⚠️ Mecha de rechazo")
    if risk_off:
        score -= 15
        reasons.append("⚠️ BTC cayendo")
    return max(0, min(100, score)), reasons


def score_accumulation(candles, funding=None):
    """Bot 2 (velas 15m). Compresión + volumen creciendo sin que el precio se haya ido.
    Devuelve (puntos, motivos, nivel_de_ruptura, stop) o None."""
    if len(candles) < 120:
        return None
    closes = [c[4] for c in candles]
    price = closes[-1]
    volume = [c[5] * c[4] for c in candles]
    change = (price / closes[-17] - 1) * 100  # últimas 4 h
    base_volume = mean(volume[-104:-8])
    vratio = mean(volume[-8:]) / base_volume if base_volume else 0
    widths = bandwidths(closes)
    history = widths[-150:]
    rank = sum(w < min(widths[-8:]) for w in history) / len(history)
    if not -3 <= change <= 6 or vratio < 1.3 or rank > 0.35:
        return None

    score = clip((0.35 - rank) / 0.25) * 30 + clip((vratio - 1) / 1.5) * 30
    reasons = [f"Compresión: volatilidad en el {rank:.0%} más bajo",
               f"Volumen {vratio:.1f}x en 2 h con el precio {change:+.1f}%"]
    if ema(closes[-60:], 9) > ema(closes[-60:], 21):
        score += 15
        reasons.append("EMA 9 sobre EMA 21")
    resistance = max(c[2] for c in candles[-97:-1])
    if price >= resistance * 0.97:
        score += 15
        reasons.append("Pegado a la resistencia de 24 h")
    if min(c[3] for c in candles[-16:]) > min(c[3] for c in candles[-48:-16]):
        score += 10
        reasons.append("Mínimos crecientes")
    if funding is not None and funding <= -0.0003:
        score += 10
        reasons.append(f"Funding {funding:.3%}: muchos cortos (posible squeeze)")
    low = min(c[3] for c in candles[-24:])
    stop = min(max(low, resistance * 0.92), resistance * 0.98)
    return min(100, score), reasons, resistance, stop
