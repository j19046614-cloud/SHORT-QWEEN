"""Repite la estrategia sobre el histórico de un par, vela a vela y sin mirar el futuro."""
import config as cfg
from strategy import DAY, M5, open_trade, setup, step, trigger, with_today


async def follow(market, symbol, t):
    while t["status"] == "open":
        candles = await market.candles(symbol, "5m", 1000, since=t["last"] + M5)
        new = [c for c in candles if c[0] > t["last"]]
        if not new:
            return
        for c in new:
            step(t, c)
            if t["status"] != "open":
                t["closed"] = c[0] + M5
                break


async def backtest(market, symbol, days=365):
    daily = await market.candles(symbol, "1d", days)
    unit = market.unit(symbol)
    trades, free_at = [], 0
    for i in range(25, len(daily)):
        start = daily[i][0]
        # filtro previo: si el día completo no llega a parabólica, ningún momento de él llega
        if start + DAY <= free_at or not setup(daily[:i + 1], unit):
            continue
        candles = await market.candles(symbol, "5m", 576, since=start - DAY)
        for j, c in enumerate(candles):
            attempts = sum(t["opened"] > c[0] - 3 * DAY for t in trades)  # igual que en vivo
            if not start <= c[0] < start + DAY or c[0] < free_at or attempts >= cfg.MAX_ATTEMPTS:
                continue
            seen = candles[:j + 1]
            info = setup(with_today(daily[:i + 1], seen), unit)
            sig = info and trigger(seen, info, start)
            if sig:
                t = open_trade(sig, info)
                await follow(market, symbol, t)
                trades.append(t)
                free_at = t.get("closed", float("inf"))
    return trades


def report(base, trades):
    done = [t for t in trades if t["status"] != "open"]
    if not done:
        return f"🧪 {base}: ninguna entrada en el histórico. Este setup es poco frecuente."
    total = sum(t["r"] for t in done)
    wins = sum(t["r"] > 0 for t in done)
    out = [f"🧪 <b>{base}</b> · operaciones: {len(done)} · ganadoras: {wins} · total {total:+.1f}R"]
    out += [f"{t['status']}: {t['r']:+.1f}R" for t in done[-8:]]
    out.append("Con comisiones; sin funding (ni su filtro) ni deslizamiento. Un par no demuestra nada: prueba muchos.")
    return "\n".join(out)
