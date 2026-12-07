"""Analisis EN VIVO repartido en todos los nucleos del procesador.

Al cierre de cada vela, los mercados se dividen en grupos y cada nucleo analiza su grupo
AL MISMO TIEMPO: estrategia asignada, 20+ reglas, figuras, IA y las 8 estrategias de simulacion.
"""
import ia
from analisis import analizar
from strategy import ESTRATEGIAS, NOMBRES, signal

ESTR_SIM = dict(ESTRATEGIAS)
ESTR_SIM["ia"] = ia.e_ia


CONTRARIAS = ("reversion", "agotamiento", "rechazo")
A_FAVOR = ("tendencia", "impulso", "pro_signal", "confluencia", "ia")


def regimen_mercado(v, n=100, umbral=0.10):
    """Autocorrelacion lag-1 de los retornos: >0 tiende a CONTINUAR, <0 tiende a REBOTAR.
    Con ~100 velas, |rho| < 0.10 no se distingue del azar (error estandar ~ 1/sqrt(n))."""
    c = [x["close"] for x in v[-(n + 1):]]
    r = [c[i] - c[i - 1] for i in range(1, len(c))]
    if len(r) < 30:
        return "aleatorio", 0.0
    a, b = r[1:], r[:-1]
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    rho = cov / ((va * vb) ** 0.5) if va and vb else 0.0
    if rho >= umbral:
        return "tendencia", round(rho, 3)
    if rho <= -umbral:
        return "rebote", round(rho, 3)
    return "aleatorio", round(rho, 3)


def analizar_mercado(job, cfg, modelo, sim):
    ia.MODELO = modelo
    v = job["v"]
    estr, extra = job["estr"], job["extra"]
    fn = ESTRATEGIAS[estr]
    try:
        d, info = fn(v, cfg, extra)
        if d and d in job["castig"]:
            d, _ = fn(v, cfg, extra + 6)
    except Exception:
        d, info = None, {}
    info = dict(info or {})
    info["tipo"], info["estr"] = NOMBRES.get(estr, estr), estr
    sesgo, votos, regimen = analizar(v)
    info["sesgo"] = sesgo
    if "tendencia" not in info or info.get("rsi") is None:
        closes = [x["close"] for x in v]
        _, inf2 = signal(closes, cfg["ema_rapida"], cfg["ema_lenta"], cfg["rsi_periodo"],
                         cfg["rsi_bajo"], cfg["rsi_alto"], cfg["tendencia"])
        info.setdefault("tendencia", inf2.get("tendencia"))
        if info.get("rsi") is None:
            info["rsi"] = inf2.get("rsi")
    sims, ia_p = [], None
    if sim:
        for en, f2 in ESTR_SIM.items():
            try:
                dd, ii = f2(v, cfg, 0)
            except Exception:
                dd, ii = None, {}
            if en == "ia" and ii.get("ia_p") is not None:
                ia_p = ii["ia_p"]
            if dd:
                sims.append((en, dd))
    elif modelo is not None and job.get("visible"):
        x = ia.rasgos(v)
        if x:
            ia_p = ia.predecir(modelo, x)
    if ia_p is not None:
        info["ia_p"] = round(ia_p, 3)
    reg, rho = regimen_mercado(v, umbral=cfg.get("reg_umbral", 0.10))
    info["reg"], info["rho"] = reg, rho
    return {"key": job["key"], "d": d, "info": info, "sesgo": sesgo, "votos": votos,
            "regimen": regimen, "sims": sims, "reg": reg, "rho": rho}


def analizar_lote(jobs, cfg, modelo, sim):
    return [analizar_mercado(j, cfg, modelo, sim) for j in jobs]
