"""Calculo del backtest en PROCESOS separados (no frena al escaner en vivo)."""
import math

from strategy import ESTRATEGIAS
import ia


def _simular(velas, fn, cfg, extra, desde, hasta):
    w = l = 0
    for i in range(desde, hasta):
        d, _ = fn(velas[i - 120:i + 1], cfg, extra)
        c0, c1 = velas[i]["close"], velas[i + 1]["close"]
        if not d or c1 == c0:
            continue
        if (c1 > c0) == (d == "call"):
            w += 1
        else:
            l += 1
    return w, l


def p_suerte(w, n):
    if n <= 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(w, n + 1)) / 2 ** n


def filas_ia(velas, corte, paso=2):
    """Ejemplos (rasgos, siguiente vela sube?) para entrenar la IA. Entrenamiento: antes del corte."""
    tr, va = ([], []), ([], [])
    for i in range(130, len(velas) - 1, paso):
        c0, c1 = velas[i]["close"], velas[i + 1]["close"]
        if c1 == c0:
            continue
        x = ia.rasgos(velas[i - 120:i + 1])
        if x is None:
            continue
        dst = tr if i < corte else va
        dst[0].append(x)
        dst[1].append(1 if c1 > c0 else 0)
    return tr, va


def evaluar(velas, cfg, extra, payout):
    """Prueba todas las estrategias: elige con el 70% de las velas y valida con el 30% restante."""
    corte = int(len(velas) * 0.7)
    pay = payout or 0.8
    ia_tr, ia_va = filas_ia(velas, corte)
    pw, pl = _simular(velas, ESTRATEGIAS["pro_signal"], cfg, extra, 130, len(velas) - 1)
    forzada = cfg.get("estrategia", "auto")
    candidatas = ESTRATEGIAS if forzada not in ESTRATEGIAS else {forzada: ESTRATEGIAS[forzada]}
    mejor = None
    for nombre_e, fn in candidatas.items():
        w, l = _simular(velas, fn, cfg, extra, 130, corte)
        n = w + l
        if n < max(6, int(cfg["bt_min_ops"] * 0.7)):
            continue
        wr = w / n
        ev = wr * pay - (1 - wr)
        score = ev * math.sqrt(n)
        if ev > 0 and (mejor is None or score > mejor["score"]):
            mejor = {"estr": nombre_e, "score": score, "wr_ent": wr, "n_ent": n}
    if not mejor:
        return {"n": 0, "w": 0, "wr": 0, "ev": -1, "estr": None, "pro": [pw, pl], "ia": (ia_tr, ia_va)}
    w, l = _simular(velas, ESTRATEGIAS[mejor["estr"]], cfg, extra, corte, len(velas) - 1)
    n = w + l
    wr = w / n if n else 0
    return {"estr": mejor["estr"], "n": n, "w": w, "wr": round(wr, 3), "ev": round(wr * pay - (1 - wr), 3),
            "wr_ent": round(mejor["wr_ent"], 3), "n_ent": mejor["n_ent"], "pro": [pw, pl],
            "p": round(p_suerte(w + round(mejor["wr_ent"] * mejor["n_ent"]), n + mejor["n_ent"]), 5),
            "ia": (ia_tr, ia_va)}


def _ema(x, n):
    k = 2 / (n + 1)
    out = [None] * len(x)
    if len(x) < n:
        return out
    m = sum(x[:n]) / n
    out[n - 1] = m
    for i in range(n, len(x)):
        m = x[i] * k + m * (1 - k)
        out[i] = m
    return out


def estudio_script(velas, vencs=(1, 2, 3, 5), fast=9, slow=21):
    """Mide el script PRO SIGNAL (EMA 9/21) en velas reales.
    modo 'cruce'    : entra solo en la vela del cruce (la flecha BUY/SELL)
    modo 'tendencia': entra en CADA vela a favor mientras EMA9 siga del lado correcto de EMA21
    Devuelve {(modo, venc): [ganadas, total]}"""
    c = [v["close"] for v in velas]
    o = [v.get("open", v["close"]) for v in velas]
    ef, es = _ema(c, fast), _ema(c, slow)
    out = {}
    for i in range(slow + 1, len(c) - max(vencs)):
        if ef[i] is None or es[i] is None or ef[i - 1] is None or es[i - 1] is None:
            continue
        senales = []
        if ef[i] > es[i] and ef[i - 1] <= es[i - 1]:
            senales.append(("cruce", "call"))
        elif ef[i] < es[i] and ef[i - 1] >= es[i - 1]:
            senales.append(("cruce", "put"))
        if ef[i] > es[i] and c[i] > ef[i] and c[i] > o[i]:
            senales.append(("tendencia", "call"))
        elif ef[i] < es[i] and c[i] < ef[i] and c[i] < o[i]:
            senales.append(("tendencia", "put"))
        for modo, d in senales:
            for v in vencs:
                fin = c[i + v]
                if fin == c[i]:
                    continue
                k = (modo, v)
                r = out.setdefault(k, [0, 0])
                r[1] += 1
                if (fin > c[i]) == (d == "call"):
                    r[0] += 1
    return out
