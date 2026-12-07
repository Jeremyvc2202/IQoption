"""IA: regresion logistica entrenada con velas reales de todos los mercados.

Aprende la probabilidad de que la PROXIMA vela cierre arriba, a partir de ~20 rasgos
de las velas cerradas. Se valida con velas que nunca vio durante el entrenamiento.
Sin librerias externas (python puro) para que funcione en cualquier PC.
"""
import math
import random

from analisis import adx, agrupar, analizar, ema_series, macd, rsi_series, stoch

MODELO = None   # {"w": [...], "b": float, "mu": [...], "sd": [...], ...} lo asigna el motor


NOMBRES_RASGOS = [
    "ret1", "ret2", "ret3", "ret5", "ret10", "rsi", "rsi_pend", "macd_hist", "estoc_k", "bollinger_b",
    "adx", "ema9_21", "ema21_50", "cuerpo", "mecha_sup", "mecha_inf", "verdes5", "dist_max60",
    "dist_min60", "tend5m", "sesgo", "volatilidad",
]


def rasgos(v):
    """Vector de rasgos de una ventana de velas cerradas (la ultima es la mas reciente)."""
    if len(v) < 60:
        return None
    o = [x.get("open", x["close"]) for x in v]
    c = [x["close"] for x in v]
    h = [x.get("max", x["close"]) for x in v]
    l = [x.get("min", x["close"]) for x in v]
    mov = [abs(c[i] - c[i - 1]) for i in range(-20, 0)]
    vol = (sum(mov) / len(mov)) or 1e-12
    r = rsi_series(c)
    _, hist = macd(c)
    k, _ = stoch(h, l, c)
    a, _, _ = adx(h, l, c)
    e9, e21, e50 = ema_series(c, 9), ema_series(c, 21), ema_series(c, 50)
    w = c[-20:]
    m = sum(w) / 20
    sd = math.sqrt(sum((x - m) ** 2 for x in w) / 20) or 1e-12
    rango = (h[-1] - l[-1]) or 1e-12
    hi60, lo60 = max(h[-60:]), min(l[-60:])
    c5 = [x["close"] for x in agrupar(v, 5)]
    f5, s5 = ema_series(c5, 9), ema_series(c5, 21)
    sesgo, _, _ = analizar(v)
    return [
        (c[-1] - c[-2]) / vol, (c[-1] - c[-3]) / vol, (c[-1] - c[-4]) / vol,
        (c[-1] - c[-6]) / vol, (c[-1] - c[-11]) / vol,
        (r[-1] - 50) / 50 if r else 0, (r[-1] - r[-3]) / 20 if len(r) > 3 else 0,
        (hist[-1] / vol) if hist else 0, ((k[-1] - 50) / 50) if k else 0,
        (c[-1] - m) / (2 * sd), ((a or 0) - 25) / 25,
        (e9[-1] - e21[-1]) / vol if e21 else 0, (e21[-1] - e50[-1]) / vol if e50 else 0,
        (c[-1] - o[-1]) / rango, (h[-1] - max(o[-1], c[-1])) / rango, (min(o[-1], c[-1]) - l[-1]) / rango,
        sum(1 for i in range(-5, 0) if c[i] > o[i]) / 5 - 0.5,
        (hi60 - c[-1]) / ((hi60 - lo60) or 1e-12), (c[-1] - lo60) / ((hi60 - lo60) or 1e-12),
        ((f5[-1] - s5[-1]) / vol) if s5 else 0, sesgo / 100, math.log(vol / (abs(c[-1]) or 1) + 1e-12) / 10,
    ]


def _sig(z):
    if z < -30:
        return 1e-13
    if z > 30:
        return 1 - 1e-13
    return 1 / (1 + math.exp(-z))


def entrenar(Xtr, ytr, Xva, yva, epocas=4, lr=0.05, l2=1e-3, margen=0.08):
    """Entrena y devuelve el modelo con su acierto REAL en validacion (velas no vistas)."""
    nf = len(Xtr[0])
    mu = [sum(x[j] for x in Xtr) / len(Xtr) for j in range(nf)]
    sd = [math.sqrt(sum((x[j] - mu[j]) ** 2 for x in Xtr) / len(Xtr)) or 1.0 for j in range(nf)]
    norm = lambda x: [max(-5.0, min(5.0, (x[j] - mu[j]) / sd[j])) for j in range(nf)]
    Xn = [norm(x) for x in Xtr]
    w, b = [0.0] * nf, 0.0
    idx = list(range(len(Xn)))
    rnd = random.Random(7)
    for ep in range(epocas):
        rnd.shuffle(idx)
        paso = lr / (1 + ep)
        for i in idx:
            x, y = Xn[i], ytr[i]
            p = _sig(b + sum(wj * xj for wj, xj in zip(w, x)))
            g = p - y
            b -= paso * g
            for j in range(nf):
                w[j] -= paso * (g * x[j] + l2 * w[j])
    modelo = {"w": w, "b": b, "mu": mu, "sd": sd, "rasgos": NOMBRES_RASGOS}

    def acierto(X, Y, solo_seguras):
        ok = n = 0
        for x, y in zip(X, Y):
            p = predecir(modelo, x)
            if solo_seguras and abs(p - 0.5) < margen:
                continue
            n += 1
            ok += 1 if (p > 0.5) == (y == 1) else 0
        return (ok / n if n else 0), n
    modelo["acc_ent"], modelo["n_ent"] = acierto(Xtr, ytr, False)
    modelo["acc_val"], modelo["n_val"] = acierto(Xva, yva, False)
    modelo["acc_seg"], modelo["n_seg"] = acierto(Xva, yva, True)
    modelo["margen"] = margen
    # rasgos mas influyentes (para mostrar que "mira" la IA)
    modelo["top"] = sorted(zip(NOMBRES_RASGOS, w), key=lambda t: -abs(t[1]))[:6]
    return modelo


def predecir(modelo, x):
    nf = len(modelo["w"])
    z = modelo["b"]
    for j in range(nf):
        xn = max(-5.0, min(5.0, (x[j] - modelo["mu"][j]) / modelo["sd"][j]))
        z += modelo["w"][j] * xn
    return _sig(z)


def e_ia(v, cfg, extra=0):
    """Estrategia IA: opera cuando el modelo esta seguro (probabilidad lejos de 50%)."""
    if MODELO is None:
        return None, {"rsi": None}
    x = rasgos(v)
    if x is None:
        return None, {"rsi": None}
    p = predecir(MODELO, x)
    margen = cfg.get("ia_margen", MODELO.get("margen", 0.08))
    info = {"rsi": None, "ia_p": round(p, 3)}
    if p >= 0.5 + margen:
        return "call", info
    if p <= 0.5 - margen:
        return "put", info
    return None, info
