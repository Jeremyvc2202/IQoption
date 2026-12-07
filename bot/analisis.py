"""Motor de analisis tecnico por confluencia.

Cada regla clasica del trading "vota" subida (+) o bajada (-) con un peso.
El sesgo final va de -100 (bajada fuerte) a +100 (subida fuerte).
El ADX decide el regimen: con tendencia pesan mas las reglas de tendencia;
en mercado lateral pesan mas las de rebote (osciladores, bandas, soportes).
"""
import math


# ------------------------------------------------------------ indicadores
def ema_series(x, n):
    if len(x) < n:
        return []
    k = 2 / (n + 1)
    out = [sum(x[:n]) / n]
    for v in x[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi_series(c, n=14):
    if len(c) <= n + 1:
        return []
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    g, l = g / n, l / n
    out = [100 - 100 / (1 + g / l) if l else 100.0]
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        out.append(100 - 100 / (1 + g / l) if l else 100.0)
    return out


def macd(c, f=12, s=26, sig=9):
    ef, es = ema_series(c, f), ema_series(c, s)
    if not es:
        return [], []
    ef = ef[-len(es):]
    line = [a - b for a, b in zip(ef, es)]
    signal = ema_series(line, sig)
    if not signal:
        return [], []
    line = line[-len(signal):]
    return line, [a - b for a, b in zip(line, signal)]


def stoch(h, l, c, n=14, d=3):
    k = []
    for i in range(n - 1, len(c)):
        hh, ll = max(h[i - n + 1:i + 1]), min(l[i - n + 1:i + 1])
        k.append(50.0 if hh == ll else 100 * (c[i] - ll) / (hh - ll))
    dd = [sum(k[i - d + 1:i + 1]) / d for i in range(d - 1, len(k))]
    return k[-len(dd):], dd


def adx(h, l, c, n=14):
    if len(c) < 2 * n + 2:
        return None, None, None
    tr, pdm, mdm = [], [], []
    for i in range(1, len(c)):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(up if up > dn and up > 0 else 0)
        mdm.append(dn if dn > up and dn > 0 else 0)
        tr.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))

    def wilder(x):
        s = sum(x[:n])
        out = [s]
        for v in x[n:]:
            s = s - s / n + v
            out.append(s)
        return out
    atr, p, m = wilder(tr), wilder(pdm), wilder(mdm)
    pdi = [100 * a / b if b else 0 for a, b in zip(p, atr)]
    mdi = [100 * a / b if b else 0 for a, b in zip(m, atr)]
    dx = [100 * abs(a - b) / (a + b) if a + b else 0 for a, b in zip(pdi, mdi)]
    if len(dx) < n:
        return None, None, None
    a = sum(dx[:n]) / n
    for v in dx[n:]:
        a = (a * (n - 1) + v) / n
    return a, pdi[-1], mdi[-1]


def agrupar(v, k):
    """Convierte velas de 1 min en velas de k min (multi-temporalidad)."""
    out = []
    usable = len(v) - len(v) % k
    for i in range(len(v) - usable, len(v), k):
        g = v[i:i + k]
        out.append({"open": g[0]["open"], "close": g[-1]["close"],
                    "max": max(x["max"] for x in g), "min": min(x["min"] for x in g)})
    return out


# ------------------------------------------------------------ figuras clasicas
def figuras(o, h, l, c):
    """Patrones de velas y figuras chartistas clasicas. Devuelve [(nombre, voto, detalle)]."""
    out = []
    body = lambda i: c[i] - o[i]
    size = lambda i: abs(c[i] - o[i])
    rango = lambda i: (h[i] - l[i]) or 1e-12
    prom = sum(abs(c[i] - o[i]) for i in range(-20, 0)) / 20 or 1e-12
    # Tres soldados blancos / tres cuervos negros
    if all(body(i) > 0 and size(i) > 0.6 * prom for i in (-3, -2, -1)) and c[-1] > c[-2] > c[-3]:
        out.append(("Figura", 1.2, "tres soldados blancos"))
    elif all(body(i) < 0 and size(i) > 0.6 * prom for i in (-3, -2, -1)) and c[-1] < c[-2] < c[-3]:
        out.append(("Figura", -1.2, "tres cuervos negros"))
    # Estrella de la manana / de la tarde
    if body(-3) < 0 and size(-3) > prom and size(-2) < 0.4 * prom and body(-1) > 0 and c[-1] > (o[-3] + c[-3]) / 2:
        out.append(("Figura", 1.3, "estrella de la manana"))
    elif body(-3) > 0 and size(-3) > prom and size(-2) < 0.4 * prom and body(-1) < 0 and c[-1] < (o[-3] + c[-3]) / 2:
        out.append(("Figura", -1.3, "estrella de la tarde"))
    # Harami
    if body(-2) < 0 and body(-1) > 0 and size(-2) > prom and max(o[-1], c[-1]) < o[-2] and min(o[-1], c[-1]) > c[-2]:
        out.append(("Figura", 0.8, "harami alcista"))
    elif body(-2) > 0 and body(-1) < 0 and size(-2) > prom and max(o[-1], c[-1]) < c[-2] and min(o[-1], c[-1]) > o[-2]:
        out.append(("Figura", -0.8, "harami bajista"))
    # Pinzas (tweezer) suelo / techo
    tol = prom * 0.04
    mecha_inf = lambda i: min(o[i], c[i]) - l[i]
    mecha_sup = lambda i: h[i] - max(o[i], c[i])
    if abs(l[-1] - l[-2]) < tol and body(-2) < 0 and body(-1) > 0             and mecha_inf(-1) > 0.5 * prom and mecha_inf(-2) > 0.5 * prom:
        out.append(("Figura", 0.9, "pinzas de suelo"))
    elif abs(h[-1] - h[-2]) < tol and body(-2) > 0 and body(-1) < 0             and mecha_sup(-1) > 0.5 * prom and mecha_sup(-2) > 0.5 * prom:
        out.append(("Figura", -0.9, "pinzas de techo"))
    # Linea penetrante / nube oscura
    if body(-2) < 0 and body(-1) > 0 and o[-1] <= c[-2] and c[-1] > (o[-2] + c[-2]) / 2 and c[-1] < o[-2]:
        out.append(("Figura", 1.0, "linea penetrante"))
    elif body(-2) > 0 and body(-1) < 0 and o[-1] >= c[-2] and c[-1] < (o[-2] + c[-2]) / 2 and c[-1] > o[-2]:
        out.append(("Figura", -1.0, "nube oscura"))
    # Doble suelo / doble techo (dos minimos/maximos parecidos en las ultimas 40 velas)
    if len(c) >= 45:
        lows = [i for i in range(-40, -3) if l[i] == min(l[i - 3:i + 4] if i + 4 < 0 else l[i - 3:])]
        highs = [i for i in range(-40, -3) if h[i] == max(h[i - 3:i + 4] if i + 4 < 0 else h[i - 3:])]
        r40 = (max(h[-40:]) - min(l[-40:])) or 1e-12
        if len(lows) >= 2 and abs(l[lows[-1]] - l[lows[-2]]) < 0.08 * r40 and lows[-1] - lows[-2] >= 5                 and c[-1] > l[lows[-1]] + 0.35 * r40:
            out.append(("Figura", 1.1, "doble suelo"))
        elif len(highs) >= 2 and abs(h[highs[-1]] - h[highs[-2]]) < 0.08 * r40 and highs[-1] - highs[-2] >= 5                 and c[-1] < h[highs[-1]] - 0.35 * r40:
            out.append(("Figura", -1.1, "doble techo"))
    # Vela interna (inside bar) rota
    if h[-2] < h[-3] and l[-2] > l[-3]:
        if c[-1] > h[-2]:
            out.append(("Figura", 0.7, "ruptura de vela interna al alza"))
        elif c[-1] < l[-2]:
            out.append(("Figura", -0.7, "ruptura de vela interna a la baja"))
    return out


# ------------------------------------------------------------ analisis
def analizar(v):
    """v: velas cerradas (dicts open/close/max/min), la ultima es la mas reciente.
    Devuelve (sesgo -100..100, lista de votos [(regla, voto -1..1, detalle)], regimen)."""
    if len(v) < 60:
        return 0, [], "?"
    o = [x.get("open", x["close"]) for x in v]
    c = [x["close"] for x in v]
    h = [x.get("max", x["close"]) for x in v]
    l = [x.get("min", x["close"]) for x in v]
    votos = []

    a, pdi, mdi = adx(h, l, c)
    tendencia_fuerte = a is not None and a >= 22
    reg = "tendencia" if tendencia_fuerte else "lateral"
    wt, wr = (1.4, 0.7) if tendencia_fuerte else (0.7, 1.4)   # peso tendencia / peso rebote

    # 1. tendencia EMA 9/21/50
    e9, e21, e50 = ema_series(c, 9), ema_series(c, 21), ema_series(c, 50)
    if e50:
        if e9[-1] > e21[-1] > e50[-1] and e50[-1] > e50[-4]:
            votos.append(("Tendencia EMA", 1 * wt, "9>21>50 alcista"))
        elif e9[-1] < e21[-1] < e50[-1] and e50[-1] < e50[-4]:
            votos.append(("Tendencia EMA", -1 * wt, "9<21<50 bajista"))
        else:
            votos.append(("Tendencia EMA", 0, "mixta"))
    # 2. cruce EMA 9/21 (script PRO SIGNAL)
    if len(e21) > 2:
        f, s = e9[-len(e21):], e21
        if f[-1] > s[-1] and f[-2] <= s[-2]:
            votos.append(("PRO SIGNAL", 1 * wt, "cruce alcista"))
        elif f[-1] < s[-1] and f[-2] >= s[-2]:
            votos.append(("PRO SIGNAL", -1 * wt, "cruce bajista"))
    # 3. MACD
    ml, hist = macd(c)
    if len(hist) > 2:
        if hist[-1] > 0 and hist[-1] > hist[-2]:
            votos.append(("MACD", 0.8 * wt, "histograma sube"))
        elif hist[-1] < 0 and hist[-1] < hist[-2]:
            votos.append(("MACD", -0.8 * wt, "histograma baja"))
        elif hist[-2] <= 0 < hist[-1]:
            votos.append(("MACD", 1 * wt, "cruce alcista"))
        elif hist[-2] >= 0 > hist[-1]:
            votos.append(("MACD", -1 * wt, "cruce bajista"))
    # 4. RSI
    r = rsi_series(c)
    if len(r) > 2:
        rv = r[-1]
        if rv < 30:
            votos.append(("RSI", 1 * wr, f"sobreventa {rv:.0f}"))
        elif rv > 70:
            votos.append(("RSI", -1 * wr, f"sobrecompra {rv:.0f}"))
        elif 50 < rv < 68 and r[-1] > r[-2]:
            votos.append(("RSI", 0.5 * wt, f"impulso alcista {rv:.0f}"))
        elif 32 < rv < 50 and r[-1] < r[-2]:
            votos.append(("RSI", -0.5 * wt, f"impulso bajista {rv:.0f}"))
    # 5. Estocastico
    k, d = stoch(h, l, c)
    if len(d) > 2:
        if k[-1] > d[-1] and k[-2] <= d[-2] and d[-1] < 25:
            votos.append(("Estocastico", 1 * wr, "cruce en sobreventa"))
        elif k[-1] < d[-1] and k[-2] >= d[-2] and d[-1] > 75:
            votos.append(("Estocastico", -1 * wr, "cruce en sobrecompra"))
    # 6. Bollinger
    w = c[-20:]
    m = sum(w) / 20
    sd = math.sqrt(sum((x - m) ** 2 for x in w) / 20) or 1e-12
    pb = (c[-1] - (m - 2 * sd)) / (4 * sd)
    if pb < 0.05:
        votos.append(("Bollinger", 1 * wr, "bajo banda inferior"))
    elif pb > 0.95:
        votos.append(("Bollinger", -1 * wr, "sobre banda superior"))
    # 7. soportes y resistencias (maximos/minimos de las ultimas 60 velas)
    rng = (max(h[-60:]) - min(l[-60:])) or 1e-12
    sop, res = min(l[-60:-3]), max(h[-60:-3])
    if abs(l[-1] - sop) / rng < 0.06 and c[-1] > o[-1]:
        votos.append(("Soporte", 1.2 * wr, "rebote en soporte"))
    elif abs(h[-1] - res) / rng < 0.06 and c[-1] < o[-1]:
        votos.append(("Resistencia", -1.2 * wr, "rechazo en resistencia"))
    elif c[-1] > res:
        votos.append(("Ruptura", 1 * wt, "rompe resistencia"))
    elif c[-1] < sop:
        votos.append(("Ruptura", -1 * wt, "rompe soporte"))
    # 8. patrones de velas
    b1, b0 = c[-2] - o[-2], c[-1] - o[-1]
    cuerpo = abs(b0) or 1e-12
    rango = (h[-1] - l[-1]) or 1e-12
    if b1 < 0 < b0 and c[-1] >= o[-2] and o[-1] <= c[-2]:
        votos.append(("Patron", 1.1, "envolvente alcista"))
    elif b1 > 0 > b0 and c[-1] <= o[-2] and o[-1] >= c[-2]:
        votos.append(("Patron", -1.1, "envolvente bajista"))
    elif min(o[-1], c[-1]) - l[-1] > 2 * cuerpo and h[-1] - max(o[-1], c[-1]) < cuerpo:
        votos.append(("Patron", 0.9, "martillo"))
    elif h[-1] - max(o[-1], c[-1]) > 2 * cuerpo and min(o[-1], c[-1]) - l[-1] < cuerpo:
        votos.append(("Patron", -0.9, "estrella fugaz"))
    elif cuerpo / rango < 0.1:
        votos.append(("Patron", 0, "doji (indecision)"))
    # 8b. figuras clasicas (las que usan los traders profesionales)
    votos.extend(figuras(o, h, l, c))
    # 9. multi-temporalidad: tendencia en 5 minutos
    v5 = agrupar(v, 5)
    c5 = [x["close"] for x in v5]
    if len(c5) >= 22:
        f5, s5 = ema_series(c5, 9), ema_series(c5, 21)
        if f5[-1] > s5[-1] and c5[-1] > f5[-1]:
            votos.append(("Tendencia 5m", 1.2, "alcista en 5 min"))
        elif f5[-1] < s5[-1] and c5[-1] < f5[-1]:
            votos.append(("Tendencia 5m", -1.2, "bajista en 5 min"))
    # 10. momentum de las ultimas 3 velas
    col = [1 if c[i] > o[i] else -1 if c[i] < o[i] else 0 for i in (-3, -2, -1)]
    if sum(col) == 3:
        votos.append(("Momentum", 0.6 * wt, "3 velas verdes"))
    elif sum(col) == -3:
        votos.append(("Momentum", -0.6 * wt, "3 velas rojas"))

    peso_max = 12.5
    sesgo = max(-100, min(100, round(100 * sum(vt for _, vt, _ in votos) / peso_max * 1.6)))
    return sesgo, [(n, round(vt, 2), det) for n, vt, det in votos], reg


def e_confluencia(v, cfg, extra=0):
    """Estrategia: opera solo cuando muchas reglas coinciden."""
    sesgo, votos, reg = analizar(v)
    umbral = cfg.get("conf_umbral", 45) + extra * 2
    a_favor = sum(1 for _, vt, _ in votos if (vt > 0) == (sesgo > 0) and vt != 0)
    en_contra = sum(1 for _, vt, _ in votos if (vt > 0) != (sesgo > 0) and vt != 0)
    info = {"rsi": None, "sesgo": sesgo, "regimen": reg}
    if abs(sesgo) >= umbral and a_favor >= 3 and a_favor >= 2 * en_contra:
        return ("call" if sesgo > 0 else "put"), info
    return None, info
