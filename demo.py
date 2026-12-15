"""Demo para el jurado: una moneda inventada recorre el ciclo entero en medio minuto.
Los datos son simulados; el motor es exactamente el mismo que opera en vivo."""
import asyncio
import time

from engine import Engine
from store import Store, stats
from strategy import DAY, M5

SYMBOL = "DEMO/USDT:USDT"


def bar(ts, o, c, volume, wick=0.002):
    return [ts, o, max(o, c) * (1 + wick), min(o, c) * (1 - wick), c, volume]


class DemoMarket:
    name, label = "demo", "SIMULACIÓN"

    def __init__(self):
        self.today = int(time.time() * 1000) // DAY * DAY - 2 * DAY
        self.phase, self.price, self.upto, self.ex = "quiet", 1.0, None, self

    def unit(self, symbol):
        return 1

    def links(self, symbol):
        return "<i>Moneda inventada, datos simulados.</i>"

    async def tickers(self):
        return {SYMBOL: {"last": self.price, "vol": 8e6, "chg": 0.0}}

    async def spot_volumes(self):
        return {"DEMO": 2e6}

    async def funding_8h(self, symbol):
        return 0.0006

    async def fetch_order_book(self, symbol, limit):
        return {"bids": [[1.059, 30_000], [1.05, 30_000]], "asks": [[1.061, 9_000], [1.07, 9_000]]}

    async def fetch_trades(self, symbol, limit):
        return [{"timestamp": i * 1000, "side": "buy" if i % 4 else "sell", "cost": 900,
                 "price": 1.06, "amount": 1} for i in range(100)]

    async def candles(self, symbol, timeframe, limit, since=None):
        data = {"1d": self.daily, "15m": self.quiet, "1m": self.minutes, "5m": self.five}[timeframe]()
        if since is None:
            return data[-limit:]
        return [c for c in data if c[0] >= since][:limit]

    def quiet(self):  # compresión y volumen despertando
        out = []
        for i in range(200):
            sign = 1 if i % 2 else -1
            price = 1 + 0.04 * sign if i < 100 else \
                1 + sign * (0.006 - 0.00004 * (i - 100)) + max(0, i - 180) * 0.0002
            out.append(bar(self.today - 3 * DAY + i * 900_000, price, price, 3_000 if i >= 192 else 1_000))
        return out

    def minutes(self):  # el pump y la subida posterior
        closes = [1.0 + (i % 3) * 0.001 for i in range(87)] + [1.02, 1.04, 1.06]
        usdt = [2_000] * 87 + [20_000, 30_000, 40_000]
        if self.phase != "pump":
            closes += [1.06 + 0.008 * i for i in range(1, 31)]
            usdt += [15_000] * 30
        out, previous = [], 1.0
        for i, (c, v) in enumerate(zip(closes, usdt)):
            out.append(bar(self.today - DAY + i * 60_000, previous, c, v / c))
            previous = c
        return out

    def daily(self):
        parabolic = self.phase == "parabolic"
        closes = [1.0] * 23 + ([1.15, 1.35, 1.6, 1.9, 2.3, 2.7] if parabolic else [1.0] * 6)
        out = [bar(self.today - (29 - i) * DAY, closes[i - 1] if i else 1.0, c,
                   5e6 if i >= 23 else 1e6, 0.02) for i, c in enumerate(closes)]
        last = [self.today, 2.7, 3.22, 1.1, 1.15, 4e7] if parabolic else bar(self.today, 1.0, 1.0, 1e6)
        return out + [last]

    def five(self):  # vertical, grieta, rebote fallido y derrumbe
        closes = [2.3 + 0.4 * (i + 1) / 288 for i in range(288)]
        closes += [2.7 + 0.5 * (i + 1) / 24 for i in range(24)]
        closes += [3.1, 3.0, 2.92, 2.86, 2.82, 2.8, 2.86, 2.93, 2.96, 2.88]
        closes += [2.88 - 1.73 * (i + 1) / 60 for i in range(60)]
        out, previous = [], 2.3
        for i, c in enumerate(closes):
            out.append(bar(self.today - DAY + i * M5, previous, c, 1e5, 0.001))
            previous = c
        return out[:self.upto]


async def run_demo(say, pause=4, holder=None):
    market = DemoMarket()

    async def tagged(text, png=None):
        await say("🎬 <i>Simulación</i>\n" + text, png)

    engine = Engine([market], Store(":memory:"), tagged, mode="all")
    if holder is not None:
        holder["engine"] = engine
    await say("🎬 <b>La vida de un pump</b>\nDEMO es una moneda inventada; el motor es el real.")
    await asyncio.sleep(pause)
    await engine.scan()                                 # 1. acumulación
    await asyncio.sleep(pause)
    market.phase = "pump"
    await engine.radar()
    market.price = 1.06
    await engine.radar()                                # 2. pump: largo
    await asyncio.sleep(pause)
    market.phase = "rise"
    await engine.manage()                               # 3. objetivos del largo
    await asyncio.sleep(pause)
    market.phase, market.price = "parabolic", 2.9
    await engine.scan()                                 # 4. parabólica
    await asyncio.sleep(pause)
    market.upto = 288
    while market.upto < 322 and not engine.open_trades():
        market.upto += 1
        await engine.hunt()                             # 5. grieta: corto
    await asyncio.sleep(pause)
    market.upto = None
    await engine.manage()                               # 6. desplome
    await tagged(stats(engine.store.all()))
    return engine
