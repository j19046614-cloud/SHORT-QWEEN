# Bot de SHORTS v2.0 — BingX + MEXC → Telegram

Escanea los perpetuos USDT líquidos de **BingX** y **MEXC** buscando **shorts**: precio tocando un Order Block bajista
(rotura de estructura) con **rechazo confirmado** en la vela cerrada. Envía por Telegram entrada, SL, TP1, TP2,
régimen de mercado y confluencias. Solo velas **cerradas** (sin repintado); entrada = cierre de la vela de señal.

## Cómo decide
- **Régimen** (`short_regime.py`): `trending_down`, `trending_up`, `ranging`, `high_volatility`. Cada uno ajusta el colchón
  del SL, acorta el TP1 en rango y sube/baja el score mínimo (contratendencia: +3, alta volatilidad: +2, rango: −1).
- **Confluencias** (`short_detector.py`): OB Short, Stop Hunt (barrida de máximos), Distribución, Funding extremo,
  Volumen en declive, Liquidez objetivo más allá del TP1, Vol Spike, Delta/CVD, Multi-EX (mismo activo en 2 exchanges).
- **Aprendizaje** (`short_tracker.py`): cada señal se sigue hasta TP1 o SL (si una vela toca ambos, cuenta SL) o hasta
  `TRACK_CANDLES` velas (expira, no cuenta). Cada confluencia lleva un win rate bayesiano; con ≥5 muestras su peso
  se ajusta (Thompson Sampling, acotado). `ADAPTIVE=false` lo apaga.

## Comandos de Telegram
`/stats` (win rate, por régimen y por confluencia) · `/export` (te envía el JSON, solo al chat configurado) · `/start`

## Instalación
1. Sube **todos los archivos de este ZIP a la raíz** de un repo de GitHub (incluidos los ocultos: `.gitignore`,
   `.env.example`, `.python-version`).
2. **Telegram**: @BotFather → `/newbot` → copia el token. Escríbele `/start` a tu bot y obtén tu chat id en
   `https://api.telegram.org/bot<TOKEN>/getUpdates`.
3. **Railway**: New Project → Deploy from GitHub repo. En *Variables* añade `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.
4. **Volume (importante)**: crea un Volume montado en `/data` y añade la variable `DATA_DIR=/data`.
   Sin él, cada redeploy borra el historial y lo aprendido.
5. Deploy. Te llegará "Bot de SHORTS v2.0 iniciado".

Si BingX/MEXC no responden desde la región de Railway, el bot te avisa por Telegram con el error y reintenta cada 60 s;
prueba otra región en Settings → Region.

### Local
```bash
pip install -r requirements.txt
TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python main.py
```
Sin token, las señales se imprimen en consola.

## Notas
- Empieza con paper trading: con menos de ~100 señales resueltas el win rate no significa nada.
- Break-even con TP1 a 2R ≈ 33% de acierto antes de comisiones; `MIN_RISK_PCT` evita SL tan cortos que las comisiones se coman el R.
- Las señales son estadísticas, no garantizadas. No es consejo financiero.
