"""Prueba sin internet del ciclo completo.  python test_ciclo.py"""
import asyncio

from demo import run_demo
from strategy import open_long, open_trade, step
from web import render


async def main():
    sent = []

    async def say(text, png=None):
        sent.append((text, png))

    engine = await run_demo(say, pause=0)
    everything = "\n".join(text for text, _ in sent)
    for word in ("ACUMULACIÓN", "PUMP · LARGO", "PARABÓLICA", "PARABOLIC SHORT", "TP2"):
        assert word in everything, f"falta {word}"
    trades = engine.store.all()
    assert [t["side"] for t in trades] == ["long", "short"], trades
    assert all(t["status"] == "tp2" and t["r"] > 0 for t in trades), trades
    assert sum(bool(png) for _, png in sent) == 2, "deben salir dos gráficos"
    assert "DEMO" in render(engine, "Demo")

    long = open_long(100.0, 95.0, 107.5, 115.0, 0)           # el stop funciona en los dos sentidos
    assert step(long, [60_000, 99, 101, 94, 96, 1]) == ["stop"] and -1.1 < long["r"] < -1
    short = open_trade({"entry": 100.0, "stop": 105.0, "candle": 0}, {"sma10": 70, "sma20": 60})
    assert step(short, [300_000, 101, 106, 80, 90, 1]) == ["stop"] and -1.1 < short["r"] < -1

    still = open_long(1.0, 0.95, 1.5, 2.0, 0)                # giro: la grieta cierra el largo
    still.update(base="X", kind="pump", grade="B")
    engine.store.save(still)
    await engine.flip_longs("X", 1.1)
    assert engine.store.all()[-1]["status"] == "giro" and engine.store.all()[-1]["r"] > 1.9

    for text, png in sent:
        print(text, "[+ gráfico]" if png else "", end="\n\n")
    charts = [png for _, png in sent if png]
    for name, png in zip(("largo", "corto"), charts):
        open(f"/tmp/{name}.png", "wb").write(png)
    print("TODO OK")


if __name__ == "__main__":
    asyncio.run(main())
