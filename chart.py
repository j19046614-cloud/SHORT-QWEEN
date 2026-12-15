"""Gráfico de velas con entrada, stop y objetivos, para mandarlo por Telegram."""
import io

from matplotlib.figure import Figure

from exchange import fmt

BG, INK, MUTED, UP, DOWN = "#101a2b", "#e9eef7", "#8797b0", "#3ccf8e", "#ff6f61"


def draw(candles, title, trade):
    fig = Figure(figsize=(8, 4.5), dpi=130, facecolor=BG)
    ax = fig.subplots()
    ax.set_facecolor(BG)
    for i, candle in enumerate(candles[-120:]):
        _, o, high, low, close = candle[:5]
        color = UP if close >= o else DOWN
        ax.vlines(i, low, high, color=color, lw=0.8)
        ax.vlines(i, min(o, close), max(o, close) + (high - low) * 0.02, color=color, lw=3.5)
    levels = (("Entrada", "entry", INK), ("Stop", "stop0", DOWN), ("TP1", "tp1", UP), ("TP2", "tp2", UP))
    for name, key, color in levels:
        ax.axhline(trade[key], color=color, ls="--", lw=1, alpha=0.85)
        ax.annotate(f"{name} {fmt(trade[key])}", xy=(1, trade[key]), xycoords=("axes fraction", "data"),
                    xytext=(5, 0), textcoords="offset points", va="center", fontsize=8, color=color)
    ax.set_title(title, color=INK, loc="left", fontsize=12, fontweight="bold")
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.set_xticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", bbox_inches="tight", facecolor=BG)
    return buffer.getvalue()
