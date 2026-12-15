"""Envío de señales y comandos por Telegram."""
import asyncio
import logging

from aiohttp import ClientTimeout, FormData

log = logging.getLogger("telegram")


class Telegram:
    def __init__(self, session, token, chat_id):
        self.session, self.chat_id = session, chat_id
        self.api = f"https://api.telegram.org/bot{token}" if token else ""
        self.lock = asyncio.Lock()

    async def send(self, text, chat_id=None):
        chat = chat_id or self.chat_id
        if not self.api or not chat:
            log.info("(Telegram sin configurar)\n%s", text)
            return
        payload = {"chat_id": chat, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": True}
        async with self.lock:
            try:
                for _ in range(3):
                    async with self.session.post(f"{self.api}/sendMessage", json=payload,
                                                 timeout=ClientTimeout(total=20)) as r:
                        if r.status == 429:
                            await asyncio.sleep((await r.json())["parameters"]["retry_after"])
                            continue
                        if r.status != 200:
                            log.warning("Telegram %s: %s", r.status, await r.text())
                        break
            except Exception as e:  # sin detalle: la URL lleva el token
                log.warning("No se pudo enviar: %s", type(e).__name__)
            await asyncio.sleep(1.1)

    async def photo(self, png, caption):
        if not self.api or not self.chat_id:
            log.info("(Telegram sin configurar, con gráfico)\n%s", caption)
            return
        if len(caption) > 1024:  # límite de Telegram para pies de foto
            await self.photo(png, caption.split("\n")[0])
            return await self.send(caption)
        form = FormData({"chat_id": self.chat_id, "caption": caption, "parse_mode": "HTML"})
        form.add_field("photo", png, filename="grafico.png", content_type="image/png")
        async with self.lock:
            try:
                async with self.session.post(f"{self.api}/sendPhoto", data=form,
                                             timeout=ClientTimeout(total=30)) as r:
                    if r.status != 200:
                        log.warning("Telegram %s: %s", r.status, await r.text())
            except Exception as e:
                log.warning("No se pudo enviar el gráfico: %s", type(e).__name__)
            await asyncio.sleep(1.1)

    async def listen(self, command):
        if not self.api:
            return
        offset = 0
        while True:
            try:
                async with self.session.get(f"{self.api}/getUpdates",
                                            params={"offset": offset, "timeout": 30},
                                            timeout=ClientTimeout(total=40)) as r:
                    data = await r.json()
                if not data.get("ok"):
                    log.warning("Telegram: %s", data.get("description"))
                    await asyncio.sleep(10)
                    continue
                for update in data["result"]:
                    offset = update["update_id"] + 1
                    msg = update.get("message") or update.get("channel_post") or {}
                    chat = str(msg.get("chat", {}).get("id", ""))
                    words = (msg.get("text") or "").split()
                    if not words:
                        continue
                    cmd = words[0].split("@")[0].lower()
                    if cmd in ("/id", "/start"):
                        await self.send(f"Tu TELEGRAM_CHAT_ID es <code>{chat}</code>", chat)
                    elif chat == self.chat_id:  # solo tú puedes mandar órdenes
                        await self.send(await command(cmd, words[1:]))
            except Exception as e:
                log.warning("Escucha de comandos: %s", type(e).__name__)
                await asyncio.sleep(10)
