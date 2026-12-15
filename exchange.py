"""Futuros de MEXC y BingX vía ccxt (solo datos públicos, sin API keys)."""
import asyncio
import math
import re
from urllib.parse import quote

import ccxt.async_support as ccxt

SUFFIX = "/USDT:USDT"
SKIP = re.compile(r"^(NC(FX|SK|CO|SI)|USDC$|FDUSD$|USDE$)")


def fmt(x):
    """Precio legible, también para monedas de 0,0000x."""
    return f"{x:.{max(2, 4 - math.floor(math.log10(x)))}f}" if x > 0 else "0"


def client(name, kind):
    return getattr(ccxt, name)(
        {"enableRateLimit": True, "timeout": 20000, "options": {"defaultType": kind}})


class Perps:
    def __init__(self, name, ex=None, spot=None):
        self.name = name
        self.ex = ex or client(name, "swap")
        self.spot = spot or client(name, "spot")
        self.label = {"mexc": "MEXC", "bingx": "BingX"}.get(name, name.title()) + " futuros"

    def unit(self, symbol):
        """Tamaño del contrato (en MEXC el volumen viene en contratos)."""
        return ((self.ex.markets or {}).get(symbol) or {}).get("contractSize") or 1

    async def tickers(self):
        out = {}
        for symbol, t in (await self.ex.fetch_tickers()).items():
            # conexión solo de futuros: ccxt a veces etiqueta un ticker como spot
            base, _, tail = symbol.partition("/")
            if tail not in ("USDT", "USDT:USDT") or not t.get("last") or SKIP.search(base):
                continue
            out[base + SUFFIX] = {
                "last": t["last"],
                "vol": t.get("quoteVolume") or 0,
                "chg": ((t["last"] / t["open"] - 1) * 100 if t.get("open")
                        else t.get("percentage") or 0)}
        return out

    async def spot_volumes(self):
        raw = await self.spot.fetch_tickers()
        return {s.split("/")[0]: t.get("quoteVolume") or 0
                for s, t in raw.items() if s.partition("/")[2] in ("USDT", "USDT:USDT")}

    async def candles(self, symbol, timeframe, limit, since=None):
        params = {}
        if since is not None:
            params["until"] = since + limit * self.ex.parse_timeframe(timeframe) * 1000
        return await self.ex.fetch_ohlcv(symbol, timeframe, since, limit, params)

    async def funding_8h(self, symbol):
        """Funding normalizado a 8 h (algunas monedas cobran cada 1 o 4 h)."""
        f = await self.ex.fetch_funding_rate(symbol)
        hours = float(str(f.get("interval") or "8h").rstrip("h"))
        return f["fundingRate"] * 8 / hours

    def links(self, symbol):
        base = quote(symbol.split("/")[0])
        tv = f"https://www.tradingview.com/chart/?symbol={self.name.upper()}%3A{base}USDT.P"
        url = {"mexc": f"https://www.mexc.com/futures/{base}_USDT",
               "bingx": f"https://bingx.com/en/perpetual/{base}-USDT"}.get(self.name)
        first = f'<a href="{url}">Abrir exchange</a> · ' if url else ""
        return first + f'<a href="{tv}">TradingView</a>'

    async def close(self):
        await asyncio.gather(self.ex.close(), self.spot.close(), return_exceptions=True)
