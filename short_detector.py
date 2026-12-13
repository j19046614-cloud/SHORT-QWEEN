"""Detección de oportunidades SHORT: toque de Order Block bajista + rechazo + confluencias + régimen.
Solo analiza velas CERRADAS (sin repintado). Entrada = cierre de la vela de confirmación."""
from dataclasses import dataclass, field

import numpy as np

from indicators import atr, candle_delta, ema
from settings import cfg
from short_regime import detect_short_regime, short_regime_params
from zones import find_order_blocks


@dataclass
class ShortCandidate:
    exchange: str
    symbol: str
    base: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    zone_top: float
    zone_btm: float
    atr: float
    rel_vol: float
    ts: int                      # open time (ms) de la vela de señal
    regime: str
    rr1: float
    rr2: float
    bonus: float                 # ajuste del score mínimo según el régimen
    funding: float = 0.0
    exchanges: list = field(default_factory=list)
    features: set = field(default_factory=set)
    score: float = 0.0


def swept_high(h, c, look, recent=3):
    """Barrida de liquidez: en las últimas `recent` velas se tomó el máximo de las `look` anteriores
    y la última vela cerrada volvió por debajo de ese nivel (stop hunt)."""
    n = len(c)
    for j in range(n - recent, n):
        if j - look < 0:
            continue
        lvl = h[j - look:j].max()
        if h[j] > lvl and c[-1] < lvl:
            return True
    return False


def analyze_short_opportunity(exchange, symbol, base, candles, funding=None, tick=None):
    """Devuelve ShortCandidate (la mejor zona tocada) o None."""
    if len(candles) < max(120, cfg.pd_len + 20):
        return None
    a = np.array(candles, dtype=float)
    ts, o, h, l, c, v = a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]
    n = len(c)
    atr_arr = atr(h, l, c, 14)
    at = atr_arr[-1]
    rng = h[-1] - l[-1]
    vol_avg = v[-21:-1].mean()
    if np.isnan(at) or at <= 0 or rng <= 0 or vol_avg <= 0:
        return None

    # --- ¿rechazo en la vela de señal? (mecha superior grande o vela bajista cerrando en su mitad inferior) ---
    wick = (h[-1] - max(o[-1], c[-1])) / rng
    if not (wick >= 0.30 or (c[-1] < o[-1] and c[-1] <= (h[-1] + l[-1]) / 2)):
        return None

    if tick is None:
        tick = c[-1] * 1e-6
    _, bears = find_order_blocks(ts, o, h, l, c, v, atr_arr, cfg.ob_len, cfg.ob_pos, tick, cfg.ob_keep)
    zones = [z for z in bears if z.created_idx < n - 1 and h[-1] >= z.btm and c[-1] < z.top]
    if not zones:
        return None

    regime = detect_short_regime(a)
    params = short_regime_params(regime)

    # --- indicadores comunes a todas las zonas ---
    rel_vol = float(v[-1] / vol_avg)
    delta = candle_delta(o, h, l, c, v)
    cvd_s = ema(np.cumsum(delta), 5)
    slope = cvd_s[-1] - cvd_s[-4]
    hi, lo = h[-cfg.pd_len:].max(), l[-cfg.pd_len:].min()
    pos = (c[-1] - lo) / (hi - lo) if hi > lo else 0.5

    base_feats = {"ob_touch"}
    if swept_high(h, c, cfg.sweep_look):
        base_feats.add("stop_hunt")
    if rel_vol >= cfg.vol_mult:
        base_feats.add("vol_spike")
    if delta[-1] < 0 and slope < 0:
        base_feats.add("delta_confirm")
    if funding is not None and funding >= cfg.funding_extreme:      # longs saturados pagando funding
        base_feats.add("extreme_funding")
    # distribución: precio en zona premium + varias velas recientes rechazadas por arriba
    rr = np.maximum(h[-6:] - l[-6:], 1e-12)
    upper_w = (h[-6:] - np.maximum(o[-6:], c[-6:])) / rr
    if pos >= 0.65 and int(np.sum(upper_w >= 0.35)) >= 2:
        base_feats.add("distribution")
    # subida con volumen decreciente (las 5 velas previas vs. las 5 anteriores)
    if c[-6:-1].mean() > c[-11:-6].mean() and v[-6:-1].mean() < v[-11:-6].mean():
        base_feats.add("volume_decline")

    liq_low = l[-cfg.liq_look - 1:-1].min()
    best = None
    for z in zones:
        top_ref = max(z.top, h[-1])
        entry = c[-1]
        sl = top_ref + cfg.sl_buf * params["sl_multiplier"] * at
        risk = sl - entry
        if risk <= 0:
            continue
        risk_pct = risk / entry * 100
        if risk_pct > cfg.max_risk_pct or risk_pct < cfg.min_risk_pct or risk < 0.3 * at:
            continue

        # TP1 nunca supera RR1; en régimen de rango se acorta. TP2 mantiene la proporción RR2/RR1.
        rr1 = round(min(cfg.rr1, params["tp_multiplier"]), 2)
        rr2 = round(cfg.rr2 * rr1 / cfg.rr1, 2)
        tp1, tp2 = entry - rr1 * risk, entry - rr2 * risk
        if tp2 <= 0:
            continue

        f = set(base_feats)
        if liq_low <= tp1:                       # hay liquidez (mínimos previos) más allá del TP1
            f.add("liq_target")

        cand = ShortCandidate(exchange, symbol, base, entry, sl, tp1, tp2, z.top, z.btm, float(at), rel_vol,
                              int(ts[-1]), regime.value, rr1, rr2, float(params["min_score_bonus"]),
                              funding or 0.0, [exchange], f)
        if best is None or len(f) > len(best.features):
            best = cand
    return best
