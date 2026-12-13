"""Memoria del bot de SHORTS: registra señales, las sigue hasta TP1 o SL y aprende con Thompson Sampling.

Resultado de una señal (conservador: si una vela toca SL y TP1 a la vez, cuenta SL):
  win  = TP1 antes que SL · loss = SL antes que TP1 · exp = ninguno en TRACK_CANDLES velas (no cuenta para aprender)
"""
import asyncio
import json
import os
import time
from dataclasses import dataclass
from typing import Dict, List, Set

import numpy as np

from settings import cfg

LABELS = {
    "ob_touch": "OB Short",
    "stop_hunt": "Stop Hunt",
    "distribution": "Distribución",
    "extreme_funding": "Funding Extremo",
    "volume_decline": "Vol Declive",
    "liq_target": "Liquidez Target",
    "vol_spike": "Vol Spike",
    "delta_confirm": "Delta Confirm",
    "xex": "Multi-EX",
}

BASE_SCORE = 3.0


@dataclass
class FeatureStats:
    alpha: float = 1.0
    beta: float = 1.0

    @property
    def expected_wr(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    @property
    def samples(self) -> int:
        return int(self.alpha + self.beta - 2)

    def update(self, win: bool):
        if win:
            self.alpha += 1
        else:
            self.beta += 1

    def thompson_sample(self) -> float:
        return float(np.random.beta(self.alpha, self.beta))


class ShortTracker:
    def __init__(self):
        os.makedirs(cfg.data_dir, exist_ok=True)
        self.path = os.path.join(cfg.data_dir, "short_tracker.json")
        self.signals: List[dict] = []
        self.sent_keys: Dict[str, float] = {}
        self.feature_stats: Dict[str, FeatureStats] = {f: FeatureStats() for f in LABELS}
        self.base_min_score = cfg.min_short_score
        self.recent_results: List[bool] = []
        self._load()

    # ---------- persistencia ----------
    def _load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path) as f:
                data = json.load(f)
        except Exception as e:
            print(f"ShortTracker: archivo corrupto ({e}); se aparta como .bad y se empieza de cero")
            try:
                os.replace(self.path, self.path + ".bad")
            except Exception:
                pass
            return
        self.signals = data.get("signals", [])
        self.sent_keys = data.get("sent_keys", {})
        for feat, st in data.get("feature_stats", {}).items():
            if feat in self.feature_stats:
                self.feature_stats[feat] = FeatureStats(alpha=st.get("alpha", 1.0), beta=st.get("beta", 1.0))
        self.recent_results = data.get("recent_results", [])[-100:]
        for s in self.signals:                      # compatibilidad con registros antiguos
            s.setdefault("ts", int(s.get("t", 0) * 1000))
            s.setdefault("last_ts", s["ts"])
            s.setdefault("n", 0)
            s.setdefault("tf_ms", 0)

    def save(self):
        open_ = [s for s in self.signals if not s["resolved"]]
        done = [s for s in self.signals if s["resolved"]][-800:]
        self.signals = sorted(done + open_, key=lambda s: s["t"])
        now = time.time()
        data = {
            "signals": self.signals,
            "sent_keys": {k: v for k, v in self.sent_keys.items() if now - v < 86400},
            "feature_stats": {f: {"alpha": s.alpha, "beta": s.beta} for f, s in self.feature_stats.items()},
            "recent_results": self.recent_results[-100:],
        }
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)

    # ---------- score ----------
    def score(self, features: Set[str]) -> float:
        """Base 3.0 + peso por confluencia. Peso 1.0 por defecto; con >=5 muestras sube/baja según el win rate
        aprendido (Thompson Sampling), acotado a 0.25–2.0 para que la escala del score no se desvíe."""
        total = BASE_SCORE
        for f in features:
            st = self.feature_stats.get(f)
            if st is None:
                continue
            if cfg.adaptive and st.samples >= 5:
                total += min(2.0, max(0.25, 2.0 * st.thompson_sample()))
            else:
                total += 1.0
        return round(total, 2)

    def dynamic_min_score(self) -> float:
        if not cfg.adaptive or len(self.recent_results) < 10:
            return self.base_min_score
        last = self.recent_results[-30:]
        wr = sum(last) / len(last)
        if wr > 0.60:
            return max(5.0, self.base_min_score - 1.0)
        if wr < 0.40:
            return min(9.0, self.base_min_score + 1.5)
        return self.base_min_score

    # ---------- anti-duplicados ----------
    def already_sent(self, key: str) -> bool:
        return (time.time() - self.sent_keys.get(key, 0)) < cfg.cooldown_min * 60

    def mark_sent(self, key: str):
        self.sent_keys[key] = time.time()

    # ---------- registro y seguimiento ----------
    def add_signal(self, cand, timeframe: str, tf_ms: int = 0):
        self.signals.append({
            "t": time.time(), "ts": int(cand.ts), "last_ts": int(cand.ts), "n": 0, "tf_ms": tf_ms,
            "ex": cand.exchange, "sym": cand.symbol, "base": cand.base,
            "entry": cand.entry, "sl": cand.sl, "tp1": cand.tp1, "tp2": cand.tp2,
            "rr1": cand.rr1, "score": cand.score, "features": sorted(cand.features),
            "tf": timeframe, "regime": cand.regime, "resolved": False, "result": None,
        })

    def _step(self, s, candles, tf_ms, now_ms):
        """Avanza una señal con velas CERRADAS posteriores a la última revisada."""
        for k in candles:
            if k[0] <= s["last_ts"] or k[0] + tf_ms > now_ms:
                continue
            s["last_ts"] = k[0]
            s["n"] += 1
            if k[2] >= s["sl"]:
                s["result"] = "loss"
            elif k[3] <= s["tp1"]:
                s["result"] = "win"
            elif s["n"] >= cfg.track_candles:
                s["result"] = "exp"
            if s["result"]:
                s["resolved"] = True
                return

    def _learn(self, s):
        win = s["result"] == "win"
        for feat in s["features"]:
            if feat in self.feature_stats:
                self.feature_stats[feat].update(win)
        self.recent_results = (self.recent_results + [win])[-100:]

    async def resolve(self, clients, tf_ms: int, sem=None):
        now_ms = time.time() * 1000
        pending = [s for s in self.signals if not s["resolved"] and now_ms - s["ts"] > tf_ms]

        async def one(s):
            ex = clients.get(s["ex"])
            if ex is None:
                return
            try:
                if sem:
                    async with sem:
                        candles = await ex.fetch_ohlcv(s["sym"], s["tf"], since=s["last_ts"], limit=cfg.track_candles + 5)
                else:
                    candles = await ex.fetch_ohlcv(s["sym"], s["tf"], since=s["last_ts"], limit=cfg.track_candles + 5)
            except Exception:
                return
            self._step(s, candles or [], s.get("tf_ms") or tf_ms, now_ms)
            if s["resolved"] and s["result"] in ("win", "loss"):
                self._learn(s)

        await asyncio.gather(*[one(s) for s in pending])

    # ---------- informes ----------
    def _closed(self):
        return [s for s in self.signals if s["resolved"] and s["result"] in ("win", "loss")]

    def recent_wr(self, n: int = 30):
        r = self._closed()[-n:]
        if not r:
            return 0.0, 0
        return sum(1 for s in r if s["result"] == "win") / len(r), len(r)

    @staticmethod
    def _line(label, xs):
        if not xs:
            return None
        w = sum(1 for x in xs if x["result"] == "win")
        return f"• {label}: n={len(xs)} · WR {w / len(xs) * 100:.0f}%"

    def summary(self) -> str:
        closed = self._closed()
        wr, k = self.recent_wr(50)
        pend = sum(1 for s in self.signals if not s["resolved"])
        exp_n = sum(1 for s in self.signals if s["result"] == "exp")
        be = 100 / (1 + cfg.rr1)
        L = ["📊 <b>Estadísticas del Bot de SHORTS</b>",
             f"Señales totales: {len(self.signals)} · abiertas {pend} · expiradas {exp_n}",
             f"Resueltas (TP1/SL): {len(closed)}",
             f"Win rate (últimas 50): {wr * 100:.1f}% ({k} señales) · break-even con TP1 a {cfg.rr1}R ≈ {be:.0f}%",
             f"Score mínimo actual: {self.dynamic_min_score():.1f} · aprendizaje {'ON' if cfg.adaptive else 'OFF'}"]
        if len(closed) < 30:
            L.append("⚠️ Muestra pequeña: no saques conclusiones todavía.")

        rows = [r for r in (self._line(reg, [x for x in closed if x.get("regime") == reg])
                            for reg in sorted({x.get("regime") for x in closed if x.get("regime")})) if r]
        if rows:
            L += ["", "<b>Por régimen</b>"] + rows

        L += ["", "<b>🧠 Feature Performance (Bayesiano):</b>"]
        feats = sorted(self.feature_stats.items(), key=lambda x: x[1].expected_wr, reverse=True)
        shown = False
        for feat, st in feats:
            if st.samples >= 3:
                L.append(f"• {LABELS.get(feat, feat)}: {st.expected_wr * 100:.0f}% ({st.samples} muestras)")
                shown = True
        if not shown:
            L.append("Aún sin datos suficientes.")
        return "\n".join(L)
