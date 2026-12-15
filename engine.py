"""El cerebro: sigue cada moneda por todo su ciclo y opera en papel en los dos sentidos.
Listado → Acumulación → Pump (largo) → Parabólica → Grieta (corto)."""
import asyncio
import html
import logging
import os
import re
import time
from collections import deque

from aiohttp import ClientTimeout

import config as cfg
from analysis import levels, score_accumulation, score_pump
from backtest import backtest, report
from chart import draw
from exchange import fmt
from store import stats
from strategy import (DAY, grade, open_long, open_trade, position_size, setup, step, trigger,
                      with_today)

log = logging.getLogger("engine")
TF = {"1m": 60_000, "5m": 300_000}
STAGES = {"Listado": "📣", "Acumulación": "⏳", "Pump": "🚀", "Parabólica": "🔥", "Grieta": "🔻"}
SIDE = {"long": "largo", "short": "corto"}
EVENTS = {"be": "✅ +2R: {move} el stop a la entrada ({entry})",
          "tp1": "💰 TP1 {tp1}: cierra la mitad",
          "tp2": "🏁 TP2 {tp2}: cierra el resto",
          "stop": "🛑 Stop {stop0}: cierra",
          "breakeven": "↩️ Ha vuelto a la entrada: cierra",
          "tiempo": "⏱ Plazo agotado: cierra a mercado"}
NEWS_URL = "https://api.mexc.com/api/v3/announcements"
LISTING = re.compile(r"\b(list|lists|listing)\b", re.I)
HELP = "/mapa /abiertas /stats /probar SIMBOLO /demo /web /pausa /reanudar /id"


def now_ms():
    return int(time.time() * 1000)


class Engine:
    def __init__(self, markets, store, say, session=None, mode=None):
        self.markets = {m.name: m for m in markets}
        self.store, self.say, self.session = store, say, session
        self.mode = mode or cfg.MODE
        self.stage, self.watch, self.ratio, self.history = {}, {}, {}, {}
        self.seen, self.told, self.news, self.tasks = {}, {}, set(), set()
        self.btc_day, self.btc_move, self.offset, self.paused = 0.0, 0.0, 0, False

    def mark(self, base, stage, note):
        self.stage[base] = {"stage": stage, "note": note, "time": time.time()}

    async def once(self, key, text):
        """Aviso informativo: como mucho uno al día."""
        if not self.paused and time.time() - self.told.get(key, 0) > 86400:
            self.told[key] = time.time()
            await self.say(text)

    def open_trades(self, base=None, side=None):
        return [t for t in self.store.all() if t["status"] == "open"
                and base in (None, t["base"]) and side in (None, t["side"])]

    def can_open(self, base):
        trades, now = self.store.all(), now_ms()
        still = [t["base"] for t in trades if t["status"] == "open"]
        attempts = sum(t["base"] == base and t["opened"] > now - 3 * DAY for t in trades)
        today = sum(t["r"] for t in trades if t["status"] != "open" and t["closed"] > now - DAY)
        return (not self.paused and base not in still and len(still) < cfg.MAX_OPEN
                and attempts < cfg.MAX_ATTEMPTS and today > -cfg.DAILY_LOSS_R)

    def size_line(self, t):
        ratio = self.ratio.get(t["base"]) if t["side"] == "short" else None
        size = position_size(t["entry"], t["stop0"], ratio)
        return f"\nPosición: {size:.0f} USDT · máx. 3x, margen aislado" if size else ""

    # ---------- ciclo: parabólica y acumulación ----------
    async def scan(self):
        universe, spot = {}, {}
        for m in self.markets.values():
            try:
                tickers = await m.tickers()
            except Exception as e:
                log.warning("%s: %s", m.name, str(e)[:200])
                continue
            try:
                spot[m.name] = await m.spot_volumes()
            except Exception as e:
                log.warning("%s spot: %s", m.name, str(e)[:200])
            self.btc_day = tickers.get("BTC/USDT:USDT", {}).get("chg", self.btc_day)
            for symbol, t in tickers.items():
                base = symbol.split("/")[0]
                if t["vol"] >= cfg.MIN_VOL24_LONG and t["vol"] > universe.get(base, (0,))[0]:
                    universe[base] = (t["vol"], m, symbol, t["chg"])

        parabolic, quiet = {}, []
        for base, (volume, m, symbol, change) in universe.items():
            if volume >= cfg.MIN_VOL24 and self.mode != "long":
                try:
                    days = await m.candles(symbol, "1d", 40)
                    info = setup(days, m.unit(symbol))
                except Exception as e:
                    log.debug("%s: %s", base, e)
                    continue
                if info:
                    spot_volume = spot.get(m.name, {}).get(base)
                    self.ratio[base] = volume / spot_volume if spot_volume else None
                    parabolic[base] = (m, symbol, days, info)
                    continue
            if abs(change) <= 10:
                quiet.append(base)
        self.watch = parabolic
        for base, (m, symbol, _, info) in parabolic.items():
            note = f"+{info['gain']:.0f}%, {info['streak']} días al alza"
            self.mark(base, "Parabólica", note)
            hold = "\n🔒 Estás largo: protege ganancias." if self.open_trades(base, "long") else ""
            await self.once(base + ":parab", f"🔥 <b>{html.escape(base)}</b> en PARABÓLICA ({m.label}): {note}.\n"
                                             f"Todavía no shortear: espero la grieta.{hold}\n{m.links(symbol)}")

        if self.mode == "short":
            return
        quiet.sort()
        batch = quiet[self.offset:self.offset + cfg.HUNT_BATCH]  # va rotando
        self.offset = self.offset + cfg.HUNT_BATCH if self.offset + cfg.HUNT_BATCH < len(quiet) else 0
        for base in batch:
            _, m, symbol, _ = universe[base]
            try:
                found = score_accumulation(await m.candles(symbol, "15m", 200))
            except Exception as e:
                log.debug("%s: %s", base, e)
                continue
            if found and found[0] >= cfg.HUNT_MIN_SCORE:
                score, reasons, breakout, _ = found
                self.mark(base, "Acumulación", f"rompe en {fmt(breakout)}")
                await self.once(base + ":acum", f"⏳ <b>{html.escape(base)}</b> en ACUMULACIÓN ({m.label}) · "
                                f"{score:.0f}/100\n• " + "\n• ".join(map(html.escape, reasons))
                                + f"\nAtento si rompe <code>{fmt(breakout)}</code>.\n{m.links(symbol)}")

    # ---------- largos: pump que arranca ----------
    async def radar(self):
        if self.mode == "short":
            return
        now, moves, rising = time.time(), [], {}
        for m in self.markets.values():
            try:
                tickers = await m.tickers()
            except Exception as e:
                log.warning("%s: %s", m.name, str(e)[:200])
                continue
            for symbol, t in tickers.items():
                history = self.history.setdefault((m.name, symbol), deque())
                history.append((now, t["last"]))
                while now - history[0][0] > 300:
                    history.popleft()
                move = (t["last"] / history[0][1] - 1) * 100
                if symbol.startswith("BTC/"):
                    self.btc_move = move
                if move >= cfg.TRIGGER_PCT / 2:
                    rising.setdefault(symbol.split("/")[0], set()).add(m.name)
                if (cfg.TRIGGER_PCT <= move <= cfg.MAX_MOVE_PCT and t["chg"] <= cfg.MAX_CHANGE24
                        and cfg.MIN_VOL24_LONG <= t["vol"] <= cfg.MAX_VOL24_LONG):
                    moves.append((move, m, symbol, t))
        for move, m, symbol, t in sorted(moves, key=lambda x: x[0], reverse=True)[:6]:
            try:
                await self.try_long(m, symbol, move, t, len(rising.get(symbol.split("/")[0], ())) > 1)
            except Exception as e:
                log.warning("%s: %s", symbol, str(e)[:200])

    async def try_long(self, m, symbol, move, ticker, cross):
        base = symbol.split("/")[0]
        if not self.can_open(base):
            return
        candles, book, trades = await asyncio.gather(
            m.candles(symbol, "1m", 90), m.ex.fetch_order_book(symbol, limit=50),
            m.ex.fetch_trades(symbol, limit=100))  # MEXC no da más en futuros
        unit = m.unit(symbol)  # en MEXC el volumen viene en contratos
        candles = [c[:5] + [c[5] * unit] for c in candles]
        book = {side: [[row[0], row[1] * unit] for row in book[side]] for side in ("bids", "asks")}
        watched = self.stage.get(base, {}).get("stage") == "Acumulación"
        result = score_pump(candles, book, trades, cross, watched, self.btc_move <= -1)
        if not result or result[0] < cfg.MIN_SCORE:
            return
        score, reasons = result
        price = candles[-1][4]
        t = open_long(price, *levels(price, candles), candles[-1][0])
        t.update(base=base, ex=m.name, symbol=symbol, kind="pump",
                 grade="A+" if score >= 85 else "B" if score >= 75 else "C")
        self.store.save(t)
        self.mark(base, "Pump", f"largo en {fmt(price)}")
        text = (f"🚀 <b>PUMP · LARGO</b> · {m.label} · Calidad <b>{t['grade']}</b>\n"
                f"<b>{html.escape(base)}</b> {move:+.1f}% en 5 min · score {score:.0f}/100\n"
                + "\n".join("• " + html.escape(r) for r in reasons)
                + f"\n\nEntrada: <code>{fmt(price)}</code>\n"
                  f"Stop: <code>{fmt(t['stop0'])}</code> ({(t['stop0'] / price - 1) * 100:.1f}%)\n"
                  f"TP1: <code>{fmt(t['tp1'])}</code> · TP2: <code>{fmt(t['tp2'])}</code> · máx. {cfg.LONG_HOURS:g} h"
                + self.size_line(t) + "\n" + m.links(symbol))
        await self.say(text, draw(candles[-60:], f"{base} · 1m · LARGO", t))

    # ---------- cortos: la grieta ----------
    async def hunt(self):
        for base, item in list(self.watch.items()):
            try:
                await self.try_short(base, *item)
            except Exception as e:
                log.warning("%s: %s", base, str(e)[:200])

    async def try_short(self, base, m, symbol, days, _info):
        candles = [c for c in await m.candles(symbol, "5m", 400) if c[0] + TF["5m"] <= now_ms()]
        if not candles or candles[-1][0] == self.seen.get(base):
            return
        self.seen[base] = candles[-1][0]
        live = with_today(days, candles)
        info = setup(live, m.unit(symbol))
        sig = info and trigger(candles, info, live[-1][0])
        if not sig:
            return
        await self.flip_longs(base, sig["entry"])
        if not self.can_open(base):
            return
        funding = None
        try:
            funding = await m.funding_8h(symbol)
        except Exception as e:
            log.warning("funding %s: %s", base, str(e)[:150])
        if funding is not None and funding <= -cfg.FUNDING_BLOCK / 100:
            await self.once(base + ":funding", f"⛔ <b>{html.escape(base)}</b>: hay grieta pero el funding es "
                            f"{funding:.2%} cada 8 h. Demasiados cortos: no entrar.")
            return
        ratio = self.ratio.get(base)
        t = open_trade(sig, info)
        t.update(base=base, ex=m.name, symbol=symbol, kind=sig["kind"],
                 grade=grade(info, funding, ratio, self.btc_day, sig))
        self.store.save(t)
        self.mark(base, "Grieta", f"corto en {fmt(t['entry'])}")
        lines = [f"🔻 <b>PARABOLIC SHORT</b> · {m.label} · Calidad <b>{t['grade']}</b>",
                 f"<b>{html.escape(base)}</b> +{info['gain']:.0f}% en días · {t['kind']}",
                 f"Entrada: <code>{fmt(t['entry'])}</code>",
                 f"Stop: <code>{fmt(t['stop0'])}</code> (+{(t['stop0'] / t['entry'] - 1) * 100:.1f}%)",
                 f"TP1: <code>{fmt(t['tp1'])}</code> · TP2: <code>{fmt(t['tp2'])}</code> · máx. {cfg.MAX_DAYS:g} días"]
        if funding is not None:
            lines.append(f"Funding 8 h: {funding:+.3%}")
        if ratio and ratio >= cfg.MAX_FUT_SPOT:
            lines.append(f"⚠️ Futuros {ratio:.0f}x el spot: perfil de manipulación")
        if self.btc_day >= 3:
            lines.append("⚠️ BTC fuerte hoy: más riesgo de squeeze")
        await self.say("\n".join(lines) + self.size_line(t) + "\n" + m.links(symbol),
                       draw(candles[-150:], f"{base} · 5m · CORTO", t))

    async def flip_longs(self, base, price):
        """Si la parabólica se rompe y seguimos largos, se cierra antes de girar."""
        for t in self.open_trades(base, "long"):
            risk = abs(t["entry"] - t["stop0"])
            size = 0.5 if t["half"] else 1.0
            t["r"] += size * (price - t["entry"]) / risk - 2 * cfg.FEE_PCT / 100 * t["entry"] / risk
            t.update(status="giro", closed=now_ms())
            self.store.save(t)
            await self.say(f"🔄 <b>{html.escape(base)}</b>: la parabólica se rompe. CIERRA EL LARGO · {t['r']:+.1f}R")

    # ---------- gestión, anuncios y comandos ----------
    async def manage(self):
        for t in self.open_trades():
            size = TF[t["tf"]]
            try:
                candles = await self.markets[t["ex"]].candles(t["symbol"], t["tf"], 500, since=t["last"] + size)
            except Exception as e:
                log.warning("gestión %s: %s", t["base"], str(e)[:200])
                continue
            for c in candles:
                if c[0] <= t["last"]:
                    continue
                if c[0] + size > now_ms():
                    break
                events = step(t, c)
                if t["status"] != "open":
                    t["closed"] = c[0] + size
                self.store.save(t)
                prices = {k: fmt(t[k]) for k in ("entry", "tp1", "tp2", "stop0")}
                prices["move"] = "sube" if t["side"] == "long" else "baja"
                for event in events:
                    text = f"<b>{html.escape(t['base'])}</b> ({SIDE[t['side']]}) · " + EVENTS[event].format(**prices)
                    if event == t["status"]:
                        text += f"\nResultado: <b>{t['r']:+.1f}R</b>"
                    await self.say(text)
                if t["status"] != "open":
                    break

    async def announcements(self):
        """Anuncios de listado de MEXC: el primer eslabón del ciclo."""
        if not self.session or "mexc" not in self.markets:
            return
        async with self.session.get(NEWS_URL, params={"language": "en-US", "page": 1, "limit": 20},
                                    timeout=ClientTimeout(total=20)) as r:
            r.raise_for_status()
            data = (await r.json(content_type=None)).get("data") or []
        blocks = data if isinstance(data, list) else [data]
        items = [d for b in blocks for d in b.get("details") or [] if d.get("url")]
        first = not self.news
        for d in items:
            if d["url"] in self.news:
                continue
            self.news.add(d["url"])
            title = d.get("title", "")
            if not first and LISTING.search(title):
                found = re.search(r"\(([A-Z0-9]{2,12})\)", title)
                if found:
                    self.mark(found[1], "Listado", "anunciado en MEXC")
                await self.say(f"📣 <b>NUEVO LISTADO</b> · MEXC\n{html.escape(title)}\n{html.escape(d['url'])}")

    async def command(self, cmd, args):
        if cmd == "/mapa":
            lines = []
            for stage, icon in STAGES.items():
                coins = [f"{b} ({v['note']})" for b, v in self.stage.items() if v["stage"] == stage]
                if coins:
                    lines.append(f"{icon} {stage}: " + " · ".join(coins[-8:]))
            return html.escape("\n".join(lines)) or "El mapa está vacío todavía."
        if cmd == "/abiertas":
            rows = [f"{t['base']} {SIDE[t['side']]}: entrada {fmt(t['entry'])} · stop {fmt(t['stop'])} · "
                    f"TP1 {fmt(t['tp1'])}" for t in self.open_trades()]
            return html.escape("\n".join(rows)) or "Sin operaciones abiertas."
        if cmd == "/stats":
            return stats(self.store.all())
        if cmd == "/probar" and args:
            task = asyncio.create_task(self.probe(args[0]))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
            return "⏳ Repaso el histórico del parabolic short; puede tardar un par de minutos."
        if cmd == "/web":
            domain = os.getenv("RAILWAY_PUBLIC_DOMAIN")
            return f"Panel: https://{domain}" if domain else "Genera un dominio en Railway → Settings → Networking."
        if cmd in ("/pausa", "/reanudar"):
            self.paused = cmd == "/pausa"
            return "⏸ Sin entradas nuevas (sigo gestionando)." if self.paused else "▶️ Activo."
        return "Comandos: " + HELP

    async def probe(self, name):
        base = re.sub(r"[-_/]?USDT(:USDT)?$", "", name.upper())
        symbol = f"{base}/USDT:USDT"
        try:
            for m in self.markets.values():
                await m.ex.load_markets()
                if symbol in m.ex.markets:
                    return await self.say(report(html.escape(base), await backtest(m, symbol)))
            await self.say(f"No encuentro {html.escape(base)} en futuros.")
        except Exception as e:
            log.warning("probar %s: %s", base, str(e)[:200])
            await self.say(f"No pude probar {html.escape(base)}: {type(e).__name__}")
