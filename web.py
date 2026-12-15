"""Panel web en vivo: en qué punto del ciclo está cada moneda y qué resultados lleva."""
import html

from aiohttp import web

from engine import SIDE, STAGES
from exchange import fmt

# Las cinco fases, colocadas sobre la forma de un pump (viewBox 1000 x 170)
POINTS = ((100, 142), (300, 134), (500, 92), (700, 28), (900, 122))
CURVE = ("M0,146 C60,146 60,142 100,142 C180,142 220,134 300,134 C400,134 430,124 500,92 "
         "C580,54 630,28 700,28 C760,28 790,52 825,82 C855,108 870,122 900,122 C945,122 960,150 1000,156")
COLORS = ("#8797b0", "#6fa8ff", "#3ccf8e", "#f5b942", "#ff6f61")
STYLE = """
:root{--bg:#101a2b;--panel:#17243b;--ink:#e9eef7;--muted:#8797b0;--up:#3ccf8e;--down:#ff6f61}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 'IBM Plex Sans',system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1040px;margin:auto;padding:28px 18px}
h1{font:700 clamp(30px,6vw,52px)/1.05 'Bricolage Grotesque',system-ui,sans-serif;margin:0}
h2{font:600 20px 'Bricolage Grotesque',system-ui,sans-serif;margin:34px 0 8px}
p{margin:6px 0;color:var(--muted)}a{color:#6fa8ff}
svg{display:block;width:100%;height:auto}.cycle path{fill:none;stroke:#3a4d74;stroke-width:4}
.cycle text{fill:#101a2b;font-weight:700;font-size:16px}
.stages{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;text-align:center}
.stages b{display:block;font-size:16px}.stages span{display:block;color:var(--muted);font-size:13px}
.score{display:flex;gap:36px;flex-wrap:wrap;font:700 34px 'Bricolage Grotesque',system-ui,sans-serif}
.score small{display:block;font:400 13px 'IBM Plex Sans',system-ui,sans-serif;color:var(--muted)}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:7px 10px 7px 0;border-bottom:1px solid #253556;white-space:nowrap}
th{color:var(--muted);font-weight:400}.up{color:var(--up)}.down{color:var(--down)}
@media(max-width:700px){.stages{grid-template-columns:1fr;text-align:left}}
"""


def equity(results):
    if not results:
        return "<p>Aún no hay operaciones cerradas. La curva aparecerá con la primera.</p>"
    points = [0]
    for r in results:
        points.append(points[-1] + r)
    low, span = min(points), (max(points) - min(points)) or 1

    def y(value):
        return 130 - (value - low) / span * 120

    line = " ".join(f"{i * 1000 / (len(points) - 1):.0f},{y(p):.0f}" for i, p in enumerate(points))
    return (f'<svg viewBox="0 0 1000 140" role="img" aria-label="Curva de resultados en R">'
            f'<line x1="0" x2="1000" y1="{y(0):.0f}" y2="{y(0):.0f}" stroke="#3a4d74" stroke-dasharray="6"/>'
            f'<polyline points="{line}" fill="none" stroke="var(--up)" stroke-width="3"/></svg>')


def table(head, rows, empty):
    if not rows:
        return f"<p>{empty}</p>"
    cells = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return (f'<div class="scroll"><table><tr>{"".join(f"<th>{h}</th>" for h in head)}</tr>'
            f"{cells}</table></div>")


def render(engine, title):
    trades = engine.store.all()
    closed = sorted((t for t in trades if t["status"] != "open"), key=lambda t: t["closed"])
    results = [t["r"] for t in closed]
    wins = f"{sum(r > 0 for r in results) / len(results):.0%}" if results else "–"
    dots, columns = "", ""
    for stage, (x, y), color in zip(STAGES, POINTS, COLORS):
        coins = [(b, v["note"]) for b, v in engine.stage.items() if v["stage"] == stage]
        dots += (f'<circle cx="{x}" cy="{y}" r="17" fill="{color}"/>'
                 f'<text x="{x}" y="{y + 6}" text-anchor="middle">{len(coins)}</text>')
        rows = "".join(f"<span><strong>{html.escape(b)}</strong> {html.escape(n)}</span>" for b, n in coins[-6:])
        columns += f'<div><b style="color:{color}">{stage}</b>{rows or "<span>vacío</span>"}</div>'

    def mark(r):
        return f'<span class="{"up" if r > 0 else "down"}">{r:+.1f}R</span>'

    live = table(("Moneda", "Lado", "Entrada", "Stop", "TP1", "TP2"),
                 [(html.escape(t["base"]), SIDE[t["side"]], fmt(t["entry"]), fmt(t["stop"]),
                   fmt(t["tp1"]), fmt(t["tp2"])) for t in trades if t["status"] == "open"],
                 "Ninguna posición abierta ahora.")
    history = table(("Moneda", "Lado", "Calidad", "Salida", "Resultado"),
                    [(html.escape(t["base"]), SIDE[t["side"]], t["grade"], t["status"], mark(t["r"]))
                     for t in reversed(closed[-12:])], "Todavía nada cerrado.")
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="10">
<title>Ciclo · {title}</title>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@600;700&family=IBM+Plex+Sans:wght@400;700&display=swap" rel="stylesheet">
<style>{STYLE}</style></head><body><main>
<h1>La vida de un pump</h1>
<p>{title}. El bot sigue cada moneda desde que despierta hasta que se desploma, y opera en papel en los dos sentidos.</p>
<svg class="cycle" viewBox="0 0 1000 170" role="img" aria-label="Fases del ciclo"><path d="{CURVE}"/>{dots}</svg>
<div class="stages">{columns}</div>
<h2>Resultados en papel</h2>
<div class="score"><div>{sum(results):+.1f}R<small>total</small></div><div>{wins}<small>aciertos</small></div>
<div>{len(results)}<small>operaciones cerradas</small></div></div>
{equity(results)}
<h2>Abiertas</h2>{live}
<h2>Últimas cerradas</h2>{history}
</main></body></html>"""


async def serve(port, live, demo):
    async def index(_):
        return web.Response(text=render(live, "Mercado en vivo"), content_type="text/html")

    async def demo_page(_):
        if "engine" not in demo:
            return web.Response(text="Manda /demo al bot y recarga esta página.")
        return web.Response(text=render(demo["engine"], "SIMULACIÓN con datos inventados"),
                            content_type="text/html")

    async def health(_):
        return web.Response(text="ok")

    app = web.Application()
    app.add_routes([web.get("/", index), web.get("/demo", demo_page), web.get("/health", health)])
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    return runner
