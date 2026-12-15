"""Arranca todo: motor, Telegram, panel web y demo."""
import asyncio
import logging
import time

import aiohttp

import config as cfg
from demo import run_demo
from engine import HELP, Engine
from exchange import Perps
from store import Store
from tg import Telegram
from web import serve

log = logging.getLogger("main")


async def every(seconds, job):
    """Repite una tarea; si falla, lo anota y sigue."""
    while True:
        start = time.time()
        try:
            await job()
        except Exception as e:
            log.warning("%s: %s: %s", job.__name__, type(e).__name__, str(e)[:250])
        await asyncio.sleep(max(1, seconds - (time.time() - start)))


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    markets = [Perps(name) for name in cfg.EXCHANGES]
    async with aiohttp.ClientSession() as session:
        tg = Telegram(session, cfg.TELEGRAM_TOKEN, cfg.TELEGRAM_CHAT_ID)

        async def say(text, png=None):
            await (tg.photo(png, text) if png else tg.send(text))

        engine = Engine(markets, Store(cfg.DB_PATH), say, session)
        demo, running = {}, set()

        async def command(cmd, args):
            if cmd != "/demo":
                return await engine.command(cmd, args)
            if running:
                return "La demo ya está en marcha."
            task = asyncio.create_task(run_demo(say, holder=demo))
            running.add(task)
            task.add_done_callback(running.discard)
            return "🎬 Empieza la demo (medio minuto). En el panel: añade /demo a la dirección."

        await serve(cfg.PORT, engine, demo)
        await tg.send("🔁 CICLO en marcha\n" + HELP)
        try:
            await asyncio.gather(tg.listen(command),
                                 every(cfg.SCAN_MINUTES * 60, engine.scan),
                                 every(cfg.RADAR_SECONDS, engine.radar),
                                 every(30, engine.hunt),
                                 every(60, engine.manage),
                                 every(60, engine.announcements))
        finally:
            for m in markets:
                await m.close()


if __name__ == "__main__":
    asyncio.run(main())
