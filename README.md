# CICLO · el bot que sigue la vida entera de un pump

Casi todos los bots detectan una sola cosa. Este sigue cada moneda de los futuros de MEXC y BingX
por todo su ciclo y opera en papel en los dos sentidos: largo cuando el pump arranca y corto
cuando se rompe la parabólica. Solo usa datos públicos, sin API keys.

```mermaid
flowchart LR
  A[📣 Listado] --> B[⏳ Acumulación] --> C[🚀 Pump: LARGO] --> D[🔥 Parabólica] --> E[🔻 Grieta: CORTO]
  D -. protege el largo .-> C
  E -. cierra el largo y gira .-> C
```

## Qué lo diferencia
- **Una moneda, cinco fases.** Si el Cazador la vio acumular, el Radar le da más puntos. Si la
  parabólica se rompe con un largo abierto, el bot lo cierra y gira al corto.
- **Parabolic short de Qullamaggie adaptado a 2026:** VWAP del día en vez de apertura, filtro de
  funding, volumen de futuros frente al spot contra manipulación, stop máximo del 12 % y 3x.
- **Demo en vivo:** `/demo` recorre el ciclo con una moneda inventada en medio minuto, con el
  mismo motor que opera de verdad.
- **Gráfico en cada señal** con entrada, stop y objetivos, y **panel web** con la curva del ciclo.
- **Medición honesta:** cada operación se sigue vela a vela. `/stats` da aciertos y R reales y
  `/probar SIMBOLO` repasa un año de histórico del parabolic short.

## Puesta en marcha
1. `@BotFather` → `/newbot` y copia el token.
2. Sube los archivos a un repositorio de GitHub.
3. Railway: *New Project → Deploy from GitHub repo*.
4. Variable `TELEGRAM_TOKEN`. Escribe `/id` a tu bot y guarda el número en `TELEGRAM_CHAT_ID`.
5. Añade un *Volume* en `/data` y la variable `DB_PATH=/data/ciclo.db`.
6. Panel: *Settings → Networking → Generate Domain*. Añade `/demo` a la dirección para la simulación.

## Comandos
`/demo` · `/mapa` · `/abiertas` · `/stats` · `/probar SIMBOLO` · `/web` · `/pausa` · `/reanudar`

## Ajustes
`MODE` (all, long, short), `CAPITAL_USDT`, `RISK_PCT`, `MIN_SCORE`, `GAIN_SMALL`, `MAX_STOP_PCT`,
`FUNDING_BLOCK`, `MAX_OPEN`, `EXCHANGES`. El resto está en `config.py`.

## Guion de 60 segundos para el jurado
1. Escribe `/demo`: en medio minuto aparecen acumulación, largo, parabólica, corto y objetivos.
2. Abre el panel con `/demo` al final de la dirección: la curva muestra la fase de la moneda.
3. Enseña el panel en vivo y `/stats`: el seguimiento real de los días que lleva funcionando.
4. Cierra con la verdad: opera en papel, no promete rentabilidad y mide todo.

## Límites
- Solo avisa y opera en papel; no ejecuta órdenes. `/stats` mide las señales, no una cuenta real.
- Probado con datos simulados y con los lectores de ccxt, no contra los exchanges en vivo.
  En el primer arranque revisa los *Logs*.
- Los umbrales de cripto son una adaptación propia y no están validados.
- En un short la pérdida no tiene techo y un squeeze puede saltarse el stop. No es consejo financiero.

Prueba sin internet: `python test_ciclo.py`
