"""Bot de SHORTS v2.0 — BingX + MEXC → Telegram"""
import asyncio
import time

import ccxt.async_support as ccxt

from settings import cfg
from short_detector import analyze_short_opportunity, ShortCandidate
from short_tracker import ShortTracker, LABELS
from tg import Telegram

NAMES = {"bingx": "BingX", "mexc": "MEXC"}
tg = Telegram()
tracker = ShortTracker()


async def retry(fn, *a, **k):
    """Reintenta con espera creciente ante límites de velocidad / errores temporales."""
    for i in range(4):
        try:
            return await fn(*a, **k)
        except (ccxt.OperationFailed, ccxt.NetworkError):
            if i == 3:
                raise
            await asyncio.sleep(1.5 * (i + 1))


def fp(p):
    return f"{p:.6g}"


def tick_size(m, ref):
    p = (m.get("precision") or {}).get("price")
    try:
        if p is None:
            return ref * 1e-6
        p = float(p)
        return p if 0 < p < 1 else (10 ** -int(p) if p >= 1 else ref * 1e-6)
    except Exception:
        return ref * 1e-6


async def make_clients():
    """Carga los exchanges uno a uno. Si uno falla (bloqueo geográfico, 403, timeout…) lo cierra bien
    y sigue con los demás. Solo lanza error si NO queda ninguno."""
    clients, errors = {}, []
    for name in cfg.exchanges:
        ex, ok = None, False
        try:
            ex = getattr(ccxt, name)({"enableRateLimit": True, "options": {"defaultType": "swap"}})
            await retry(ex.load_markets)
            clients[name] = ex
            ok = True
            print(f"{name}: {len(ex.markets)} mercados cargados")
        except Exception as e:
            msg = f"{name}: {type(e).__name__}: {str(e)[:200]}"
            print("[make_clients]", msg)
            errors.append(msg)
        finally:
            if ex is not None and not ok:      # también si se cancela a mitad: nunca dejar la sesión abierta
                try:
                    await ex.close()
                except BaseException:
                    pass
    if not clients:
        raise RuntimeError("Ningún exchange disponible\n" + "\n".join(errors))
    return clients


async def universe(ex):
    """Pares USDT perpetuos activos, filtrados por volumen y ordenados."""
    syms = [s for s, m in ex.markets.items()
            if m.get("swap") and m.get("linear") and m.get("quote") == "USDT" and m.get("active") is not False]
    try:
        tk = await ex.fetch_tickers(syms)
    except Exception:
        tk = await ex.fetch_tickers()
    rows = []
    for s in syms:
        t = tk.get(s)
        if not t:
            continue
        qv = t.get("quoteVolume") or 0
        if qv >= cfg.min_vol:
            rows.append((qv, s))
    rows.sort(reverse=True)
    return [s for _, s in rows[:cfg.top_n]]


async def get_funding(ex):
    try:
        fr = await ex.fetch_funding_rates()
        return {s: v.get("fundingRate") for s, v in fr.items()}
    except Exception:
        return {}


async def scan_symbol(name, ex, sym, funding, tf_ms, sem):
    async with sem:
        try:
            raw = await retry(ex.fetch_ohlcv, sym, cfg.timeframe, limit=cfg.candles)
            now = time.time() * 1000
            if raw and raw[-1][0] + tf_ms > now:
                raw = raw[:-1]                        # descartar vela en formación
            if not raw:
                return None
            m = ex.markets[sym]
            return analyze_short_opportunity(name, sym, m["base"], raw, funding.get(sym), tick_size(m, raw[-1][4]))
        except Exception as e:
            print(f"[{name}] {sym}: {type(e).__name__}: {str(e)[:80]}")
            return None


def build_msg(c: ShortCandidate):
    grade = "A+" if c.score >= 9 else "A" if c.score >= 7.5 else "B" if c.score >= 6 else "C"
    exs = " + ".join(NAMES.get(e, e) for e in c.exchanges)
    risk = abs(c.sl - c.entry) / c.entry * 100
    feats = ", ".join(LABELS[f] for f in sorted(c.features) if f in LABELS) or "—"
    wr, k = tracker.recent_wr(30)
    hist = f"\n📈 Win rate reciente del bot: {wr * 100:.0f}% ({k} señales)" if k >= 5 else ""
    fund = f"\n💸 Funding: {c.funding * 100:+.4f}%" if c.funding else ""
    emoji = {"trending_down": "📉", "trending_up": "📈", "ranging": "↔️", "high_volatility": "⚡"}.get(c.regime, "")
    return (
        f"🔴 <b>SHORT</b> · <b>{c.base}/USDT</b> · {exs}\n"
        f"Score <b>{c.score:.1f}</b> ({grade}) · TF {cfg.timeframe} {emoji} <i>{c.regime}</i>\n\n"
        f"Zona de VENTA: {fp(c.zone_btm)} – {fp(c.zone_top)}\n"
        f"➡️ Entrada: <code>{fp(c.entry)}</code>\n"
        f"🛑 SL: <code>{fp(c.sl)}</code> ({risk:.2f}%)\n"
        f"🎯 TP1: <code>{fp(c.tp1)}</code> ({c.rr1}R)\n"
        f"🎯 TP2: <code>{fp(c.tp2)}</code> ({c.rr2}R)\n\n"
        f"✅ Confluencias: {feats}\n"
        f"📊 Vol rel: {c.rel_vol:.1f}x{fund}{hist}\n"
        f"⚠️ Riesgo sugerido ≤1% de la cuenta. No es consejo financiero."
    )


async def cycle(clients, sem):
    t0 = time.time()
    tf_ms = list(clients.values())[0].parse_timeframe(cfg.timeframe) * 1000
    await tracker.resolve(clients, tf_ms, sem)

    cands = []
    for name, ex in clients.items():
        try:
            syms = await universe(ex)
            funding = await get_funding(ex)
            res = await asyncio.gather(*[scan_symbol(name, ex, s, funding, tf_ms, sem) for s in syms])
            found = [r for r in res if r]
            print(f"[{name}] {len(syms)} pares · {len(found)} oportunidades short")
            cands += found
        except Exception as e:
            print(f"[{name}] error de ciclo: {type(e).__name__}: {e}")

    # Confirmación cruzada entre exchanges: mismo activo en 2 exchanges → factor "xex"
    groups = {}
    for c in cands:
        groups.setdefault(c.base, []).append(c)
    final = []
    for g in groups.values():
        best = max(g, key=lambda x: len(x.features))
        if len(g) > 1:
            best.features.add("xex")
            best.exchanges = sorted({x.exchange for x in g})
        best.score = tracker.score(best.features)
        final.append(best)

    min_s = tracker.dynamic_min_score()
    sent = 0
    for c in sorted(final, key=lambda x: -x.score):
        if sent >= cfg.max_per_cycle:
            break
        if c.score < min_s + c.bonus:                 # el régimen sube o baja el listón
            continue
        key = f"{c.base}:short"
        if tracker.already_sent(key):
            continue
        await tg.send(build_msg(c))
        tracker.mark_sent(key)
        tracker.add_signal(c, cfg.timeframe, tf_ms)
        sent += 1
    tracker.save()
    print(f"Ciclo {time.time() - t0:.0f}s · candidatos {len(final)} · enviadas {sent} · min_score {min_s}")


async def main():
    # Si no hay ningún exchange accesible, avisa por Telegram y reintenta cada 60 s
    # (en vez de morir y que Railway reinicie en bucle gastando crédito).
    clients, warned = None, False
    while clients is None:
        try:
            clients = await make_clients()
        except Exception as e:
            print("Arranque fallido:", e)
            if not warned:
                await tg.send(f"⚠️ <b>El bot no puede conectar con ningún exchange</b>\n<code>{str(e)[:900]}</code>\n"
                              f"Reintento cada 60 s. Si es bloqueo geográfico, cambia la región del servicio en Railway.")
                warned = True
            await asyncio.sleep(60)

    sem = asyncio.Semaphore(cfg.concurrency)
    tf_s = list(clients.values())[0].parse_timeframe(cfg.timeframe)
    poll = None
    try:
        async def on_cmd(cmd, chat):
            if cmd in ("/stats", "/status"):
                await tg.send(tracker.summary(), chat)
            elif cmd == "/export" and chat == str(cfg.tg_chat):
                await tg.send_file(tracker.path, chat)
            elif cmd == "/start":
                await tg.send("🤖 Bot de SHORTS activo. Comandos: /stats, /export", chat)

        poll = asyncio.create_task(tg.poll_commands(on_cmd))
        await tg.send(f"🤖 <b>Bot de SHORTS v2.0 iniciado</b>\n"
                      f"Exchanges: {', '.join(NAMES.get(e, e) for e in clients)} · TF {cfg.timeframe}\n"
                      f"Score mínimo: {cfg.min_short_score} · Aprendizaje: {'ON' if cfg.adaptive else 'OFF'} · "
                      f"Máx {cfg.max_per_cycle}/ciclo\nDatos en: {tracker.path}")
        last_stats = time.time()
        while True:
            try:
                await cycle(clients, sem)
            except Exception as e:
                print("Error en ciclo:", type(e).__name__, e)
            try:
                if time.time() - last_stats > cfg.stats_hours * 3600:
                    await tg.send(tracker.summary())
                    last_stats = time.time()
            except Exception as e:
                print("Error en resumen:", type(e).__name__, e)
            now = time.time()
            await asyncio.sleep(max(5, (now // tf_s + 1) * tf_s + 3 - now))   # esperar al cierre de vela
    finally:
        if poll:
            poll.cancel()
        for ex in clients.values():
            try:
                await ex.close()
            except Exception:
                pass
        await tg.close()


if __name__ == "__main__":
    asyncio.run(main())
