"""Indicadores y estrategia de senales (EMA cruce + filtro RSI)."""


def ema(values, period):
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for v in values[period:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(values, period=14):
    if len(values) <= period:
        return None
    gains, losses = 0.0, 0.0
    for i in range(1, period + 1):
        d = values[i] - values[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    avg_g, avg_l = gains / period, losses / period
    for i in range(period + 1, len(values)):
        d = values[i] - values[i - 1]
        avg_g = (avg_g * (period - 1) + max(d, 0)) / period
        avg_l = (avg_l * (period - 1) + max(-d, 0)) / period
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return 100 - 100 / (1 + rs)


def signal(closes, fast=9, slow=21, rsi_period=14, rsi_low=30, rsi_high=70, trend=50, extra=0, rapido=False):
    """Devuelve ('call'|'put'|None, info_dict).

    CALL: la EMA rapida cruza hacia arriba la lenta y el RSI no esta sobrecomprado.
    PUT : la EMA rapida cruza hacia abajo la lenta y el RSI no esta sobrevendido.
    Solo se evaluan velas cerradas.
    """
    if len(closes) < slow + 3:
        return None, {"motivo": "velas insuficientes"}
    ef, es = ema(closes, fast), ema(closes, slow)
    # alinear ambas series al final
    n = min(len(ef), len(es))
    ef, es = ef[-n:], es[-n:]
    r = rsi(closes, rsi_period)
    info = {
        "ema_rapida": round(ef[-1], 6),
        "ema_lenta": round(es[-1], 6),
        "rsi": round(r, 2) if r is not None else None,
    }
    # filtro de tendencia: solo a favor de la EMA larga y su pendiente
    alcista = bajista = True
    if trend and len(closes) >= trend + 5:
        et = ema(closes, trend)
        info["tendencia"] = "alcista" if et[-1] > et[-5] else "bajista"
        alcista = closes[-1] > et[-1] and et[-1] > et[-5]
        bajista = closes[-1] < et[-1] and et[-1] < et[-5]
    cruce_arriba = ef[-2] <= es[-2] and ef[-1] > es[-1]
    cruce_abajo = ef[-2] >= es[-2] and ef[-1] < es[-1]
    # 'extra' = nivel de exigencia (sube cuando el bot pierde)
    vela_ok_call = extra < 2 or closes[-1] > closes[-2]
    vela_ok_put = extra < 2 or closes[-1] < closes[-2]
    if cruce_arriba and alcista and vela_ok_call and r is not None and 50 + extra < r < rsi_high:
        return "call", info
    if cruce_abajo and bajista and vela_ok_put and r is not None and rsi_low < r < 50 - extra:
        return "put", info
    if rapido and r is not None and len(closes) >= 4:
        # continuacion: en tendencia, termina un retroceso y la vela vuelve a favor
        retro_baja = closes[-2] < closes[-3] and closes[-1] > closes[-2]
        retro_sube = closes[-2] > closes[-3] and closes[-1] < closes[-2]
        if alcista and ef[-1] > es[-1] and closes[-1] > ef[-1] and retro_baja and 52 + extra < r < rsi_high - 2:
            info["tipo"] = "continuacion"
            return "call", info
        if bajista and ef[-1] < es[-1] and closes[-1] < ef[-1] and retro_sube and rsi_low + 2 < r < 48 - extra:
            info["tipo"] = "continuacion"
            return "put", info
    return None, info


# ======================================================================
# Cartera de estrategias. Cada una recibe velas CERRADAS (dicts con
# open/close/max/min) y devuelve ("call"|"put"|None, info).
# El backtest elige la mejor para cada mercado.
# ======================================================================
import math


def _bb(closes, n=20, k=2.0):
    w = closes[-n:]
    m = sum(w) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in w) / n)
    return m - k * sd, m, m + k * sd


def e_tendencia(v, cfg, extra=0):
    closes = [c["close"] for c in v]
    return signal(closes, cfg["ema_rapida"], cfg["ema_lenta"], cfg["rsi_periodo"], cfg["rsi_bajo"],
                  cfg["rsi_alto"], cfg["tendencia"], extra, bool(cfg.get("modo_rapido", 1)))


def e_reversion(v, cfg, extra=0):
    """Rebote en bandas de Bollinger con RSI(7) extremo."""
    closes = [c["close"] for c in v]
    if len(closes) < 25:
        return None, {}
    lo, mid, hi = _bb(closes)
    r = rsi(closes[-30:], 7)
    info = {"rsi": round(r, 2) if r is not None else None}
    if r is None:
        return None, info
    if closes[-1] < lo and r < 25 - extra / 3:
        return "call", info
    if closes[-1] > hi and r > 75 + extra / 3:
        return "put", info
    return None, info


def e_rechazo(v, cfg, extra=0):
    """Vela de rechazo (mecha larga) en el extremo de las bandas."""
    if len(v) < 25:
        return None, {}
    c = v[-1]
    o, cl, hi_, lo_ = c["open"], c["close"], c["max"], c["min"]
    cuerpo = abs(cl - o) or 1e-12
    rango = (hi_ - lo_) or 1e-12
    mecha_inf, mecha_sup = min(o, cl) - lo_, hi_ - max(o, cl)
    closes = [x["close"] for x in v]
    lo, mid, hi = _bb(closes)
    info = {"rsi": None}
    if mecha_inf > 2 * cuerpo and mecha_inf > 0.55 * rango and lo_ <= lo:
        return "call", info
    if mecha_sup > 2 * cuerpo and mecha_sup > 0.55 * rango and hi_ >= hi:
        return "put", info
    return None, info


def e_agotamiento(v, cfg, extra=0):
    """4+ velas seguidas del mismo color: apuesta al giro."""
    if len(v) < 6:
        return None, {}
    col = [1 if x["close"] > x["open"] else -1 if x["close"] < x["open"] else 0 for x in v[-5:]]
    info = {"rsi": None}
    if all(c == 1 for c in col[-4:]):
        return "put", info
    if all(c == -1 for c in col[-4:]):
        return "call", info
    return None, info


def e_impulso(v, cfg, extra=0):
    """3 velas del mismo color con cuerpos crecientes: sigue el impulso."""
    if len(v) < 5:
        return None, {}
    a, b, c = v[-3], v[-2], v[-1]
    cuerpos = [abs(x["close"] - x["open"]) for x in (a, b, c)]
    info = {"rsi": None}
    if cuerpos[0] < cuerpos[1] < cuerpos[2]:
        if all(x["close"] > x["open"] for x in (a, b, c)):
            return "call", info
        if all(x["close"] < x["open"] for x in (a, b, c)):
            return "put", info
    return None, info


def e_pro_signal(v, cfg, extra=0):
    """Script del usuario 'PRO Senales Compra/Venta' (IQ Option):
    BUY  = EMA9 cruza hacia arriba la EMA21
    SELL = EMA9 cruza hacia abajo la EMA21
    Sin filtros adicionales, igual que el script original."""
    closes = [c["close"] for c in v]
    fast, slow = int(cfg.get("ema_rapida", 9)), int(cfg.get("ema_lenta", 21))
    if len(closes) < slow + 3:
        return None, {}
    ef, es = ema(closes, fast), ema(closes, slow)
    n = min(len(ef), len(es))
    ef, es = ef[-n:], es[-n:]
    info = {"rsi": None, "ema_rapida": round(ef[-1], 6), "ema_lenta": round(es[-1], 6)}
    if ef[-1] > es[-1] and ef[-2] <= es[-2]:
        return "call", info
    if ef[-1] < es[-1] and ef[-2] >= es[-2]:
        return "put", info
    return None, info


ESTRATEGIAS = {
    "pro_signal": e_pro_signal,
    "tendencia": e_tendencia,
    "reversion": e_reversion,
    "rechazo": e_rechazo,
    "agotamiento": e_agotamiento,
    "impulso": e_impulso,
}
NOMBRES = {"pro_signal": "Tu script PRO SIGNAL", "tendencia": "Tendencia EMA+RSI", "reversion": "Reversión Bollinger", "rechazo": "Vela de rechazo",
           "agotamiento": "Agotamiento 4 velas", "impulso": "Impulso 3 velas"}


# Motor de confluencia: todas las reglas del trading votan (ver analisis.py)
from analisis import e_confluencia  # noqa: E402

ESTRATEGIAS["confluencia"] = e_confluencia
NOMBRES["confluencia"] = "Confluencia (todas las reglas)"
