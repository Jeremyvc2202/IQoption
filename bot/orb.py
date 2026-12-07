"""ORB: puntuacion de riesgo 0-100 de cada senal (inspirada en la formula de QuantumOrb).

S = round( sum_k  w_k * clip((x_k - g_k) / (b_k - g_k), 0, 1) )

x_k = valor medido del factor k
g_k = valor "bueno" (riesgo 0)     b_k = valor "malo" (riesgo maximo)
w   = (35, 25, 20, 10, 10)  ->  0 = senal muy segura, 100 = senal muy riesgosa
"""


def clip(v, a=0.0, b=1.0):
    return max(a, min(b, v))


FACTORES = [
    # nombre,        peso, bueno, malo
    ("Consenso",      35, 0.35, 0.95),   # 1 - fuerza del sesgo a favor (0.35 = sesgo 65 a favor)
    ("IA",            25, 0.40, 0.55),   # probabilidad EN CONTRA segun la IA
    ("Historial",     20, 0.42, 0.53),   # 1 - acierto estimado (backtest + vivo)
    ("Volatilidad",   10, 1.20, 3.00),   # rango de la ultima vela / rango promedio (picos = riesgo)
    ("Payout",        10, 0.12, 0.25),   # 1 - payout
]


def puntuar(direccion, sesgo, ia_p, wr_est, velas, payout, contraria=False):
    """Devuelve (riesgo 0-100, detalle [(factor, aporte, texto)])."""
    a_favor = sesgo if direccion == "call" else -sesgo
    x_consenso = 1 - clip(a_favor / 100, -1, 1) if a_favor > 0 else 1.0
    if contraria:
        # las estrategias de rebote operan CONTRA el movimiento: el consenso de tendencia no las juzga
        x_consenso = 0.5
    x_ia = 0.5 if ia_p is None else (1 - ia_p if direccion == "call" else ia_p)
    x_hist = 1 - (wr_est if wr_est is not None else 0.5)
    rangos = [max(1e-12, v.get("max", v["close"]) - v.get("min", v["close"])) for v in velas[-21:]]
    x_vol = rangos[-1] / (sum(rangos[:-1]) / max(1, len(rangos) - 1)) if len(rangos) > 1 else 1.0
    x_pay = 1 - (payout or 0.8)
    xs = [x_consenso, x_ia, x_hist, x_vol, x_pay]
    textos = ["estrategia de rebote (neutral)" if contraria else f"sesgo {a_favor:+.0f} a favor", "sin modelo" if ia_p is None else f"{(1 - x_ia) * 100:.0f}% a favor",
              f"acierto est. {(1 - x_hist) * 100:.0f}%", f"vela {x_vol:.1f}x normal", f"payout {(1 - x_pay) * 100:.0f}%"]
    total, detalle = 0.0, []
    for (nombre, w, g, b), x, t in zip(FACTORES, xs, textos):
        aporte = round(w * clip((x - g) / (b - g)), 1)
        total += aporte
        detalle.append((nombre, aporte, t))
    return int(round(total)), detalle
