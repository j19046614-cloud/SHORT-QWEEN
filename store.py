"""Operaciones en SQLite y estadísticas en múltiplos de R."""
import json
import os
import sqlite3
from statistics import mean


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, data TEXT)")

    def save(self, t):
        if "id" not in t:
            t["id"] = self.db.execute("INSERT INTO trades(data) VALUES('')").lastrowid
        self.db.execute("UPDATE trades SET data=? WHERE id=?", (json.dumps(t), t["id"]))

    def all(self):
        return [json.loads(d) for (d,) in self.db.execute("SELECT data FROM trades WHERE data!=''")]


def stats(trades):
    closed = sorted((t for t in trades if t["status"] != "open"), key=lambda t: t["closed"])
    if not closed:
        return "Todavía no hay operaciones cerradas."
    results = [t["r"] for t in closed]
    equity = peak = drawdown = 0
    for r in results:
        equity += r
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    out = [f"📊 <b>Operaciones: {len(results)}</b> · aciertos {sum(r > 0 for r in results) / len(results):.0%}",
           f"Total {sum(results):+.1f}R · media {mean(results):+.2f}R · peor caída {drawdown:.1f}R"]
    names = {"long": "Largos", "short": "Cortos", "pump": "Pump"}
    for key, title in (("side", ""), ("grade", "Calidad "), ("kind", "Disparador: ")):
        for value in sorted({t[key] for t in closed}):
            group = [t["r"] for t in closed if t[key] == value]
            out.append(f"{title}{names.get(value, value)}: {len(group)} ops, media {mean(group):+.2f}R")
    return "\n".join(out)
