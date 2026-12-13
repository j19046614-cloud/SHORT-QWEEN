"""Detección de régimen de mercado para el bot de SHORTS.

Cada régimen ajusta el setup:
  - sl_multiplier: multiplica el colchón de ATR que se pone sobre la zona (SL más holgado si hay volatilidad).
  - tp_multiplier: R máximo del TP1 en ese régimen (nunca supera RR1; en rango se acorta).
  - min_score_bonus: puntos extra (o menos) sobre el score mínimo. En TRENDING_UP es muy exigente (short a contratendencia).
"""
from enum import Enum

import numpy as np

from indicators import atr, ema


class ShortRegime(Enum):
    TRENDING_DOWN = "trending_down"      # ideal para shorts
    TRENDING_UP = "trending_up"          # short a contratendencia: solo setups excepcionales
    RANGING = "ranging"                  # shorts en resistencia del rango
    HIGH_VOLATILITY = "high_volatility"  # SL ampliado


def detect_short_regime(candles: np.ndarray) -> ShortRegime:
    """candles: array [ts, o, h, l, c, v] de velas cerradas."""
    h, l, c = candles[:, 2], candles[:, 3], candles[:, 4]

    # 1) Volatilidad: ATR actual vs. su percentil 80
    atr_series = atr(h, l, c, 14)
    clean = atr_series[~np.isnan(atr_series)]
    if len(clean) < 50:
        return ShortRegime.RANGING
    if atr_series[-1] > np.percentile(clean, 80):
        return ShortRegime.HIGH_VOLATILITY

    # 2) Dirección: pendiente de la EMA21 en %
    ema21 = ema(c, 21)
    slope_21 = (ema21[-1] - ema21[-10]) / ema21[-10] * 100

    # 3) Eficiencia: movimiento neto / recorrido total en 20 velas
    direction = abs(c[-1] - c[-20])
    path = np.sum(np.abs(np.diff(c[-20:])))
    efficiency = direction / path if path > 0 else 0

    if not (efficiency > 0.55 and abs(slope_21) > 0.5):
        return ShortRegime.RANGING
    return ShortRegime.TRENDING_DOWN if slope_21 < 0 else ShortRegime.TRENDING_UP


_PARAMS = {
    ShortRegime.TRENDING_DOWN: {"sl_multiplier": 1.0, "tp_multiplier": 2.5, "min_score_bonus": 0.0,
                                "description": "Shorts en pullbacks a favor de la tendencia."},
    ShortRegime.TRENDING_UP: {"sl_multiplier": 1.5, "tp_multiplier": 2.0, "min_score_bonus": 3.0,
                              "description": "Contratendencia: solo setups A+."},
    ShortRegime.RANGING: {"sl_multiplier": 0.8, "tp_multiplier": 1.5, "min_score_bonus": -1.0,
                          "description": "Shorts en resistencia, objetivos cortos."},
    ShortRegime.HIGH_VOLATILITY: {"sl_multiplier": 1.8, "tp_multiplier": 3.0, "min_score_bonus": 2.0,
                                  "description": "SL ampliado, solo setups A+."},
}


def short_regime_params(regime: ShortRegime) -> dict:
    return _PARAMS[regime]
