"""Motor del bot: servidor local (solo 127.0.0.1) que controla la sesion de IQ Option.

SEGURIDAD:
  * Solo opera en cuenta PRACTICE (demo). Antes de cada operacion se verifica;
    si la cuenta no es demo, el bot se detiene y no opera.
  * La contrasena solo vive en memoria mientras el proceso corre. Nunca en disco.
  * El servidor escucha solo en 127.0.0.1 y exige el token local de data/token.txt.
"""
import logging
import os
import sys
import secrets
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime

from flask import Flask, jsonify, request

import math
from strategy import ESTRATEGIAS, NOMBRES, ema, signal
from analisis import analizar
import ia
import orb
import vivo_worker

ESTR_SIM = dict(ESTRATEGIAS)
ESTR_SIM["ia"] = ia.e_ia
NOMBRES["ia"] = "IA (aprendizaje automatico)"
from copytrade import CopyTrader

try:
    from iqoptionapi.stable_api import IQ_Option
    from broker import Broker
except ImportError:
    IQ_Option = None

logging.getLogger("werkzeug").setLevel(logging.WARNING)
try:  # la consola de Windows no soporta emojis: no debe tumbar el motor
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "..", "data")
os.makedirs(DATA, exist_ok=True)
DB_PATH = os.path.join(DATA, "trades.db")
TOKEN_PATH = os.path.join(DATA, "token.txt")
HOST, PORT = "127.0.0.1", 5055

if not os.path.exists(TOKEN_PATH):
    with open(TOKEN_PATH, "w") as f:
        f.write(secrets.token_hex(24))
with open(TOKEN_PATH) as f:
    TOKEN = f.read().strip()

app = Flask(__name__)
api_lock = threading.Lock()     # una peticion al websocket a la vez
stats_lock = threading.Lock()
logs = deque(maxlen=400)


def log(msg, level="info"):
    line = {"t": datetime.now().strftime("%H:%M:%S"), "level": level, "msg": msg}
    logs.append(line)
    print(f"[{line['t']}] {level.upper()}: {msg}", flush=True)


def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


with db() as con:
    con.execute(
        """CREATE TABLE IF NOT EXISTS trades(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT, activo TEXT, direccion TEXT, monto REAL,
            expiracion INTEGER, resultado TEXT, ganancia REAL, rsi REAL)"""
    )
    cols = [r[1] for r in con.execute("PRAGMA table_info(trades)")]
    if "origen" not in cols:
        con.execute("ALTER TABLE trades ADD COLUMN origen TEXT DEFAULT 'escaner'")
    if "estrategia" not in cols:
        con.execute("ALTER TABLE trades ADD COLUMN estrategia TEXT")
    if "demora" not in cols:
        con.execute("ALTER TABLE trades ADD COLUMN demora REAL")
    con.execute("""CREATE TABLE IF NOT EXISTS sim(
        id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, activo TEXT, estrategia TEXT, direccion TEXT,
        entrada REAL, salida REAL, resultado TEXT, payout REAL, ganancia REAL)""")
    scols = [r[1] for r in con.execute("PRAGMA table_info(sim)")]
    if "regimen" not in scols:
        con.execute("ALTER TABLE sim ADD COLUMN regimen TEXT")
    con.execute("CREATE INDEX IF NOT EXISTS sim_estr ON sim(estrategia)")
    con.execute("CREATE INDEX IF NOT EXISTS sim_merc ON sim(activo, estrategia)")

DEFAULT_CONFIG = {
    "activos": ["TODOS"],   # TODOS = todos los mercados abiertos con buen payout
    "min_payout": 0.0,      # payout minimo: con mas payout se necesita menos acierto para ganar
    "max_simultaneas": 200,  # operaciones abiertas a la vez
    "max_por_familia": 12,   # max. operaciones a la vez en la misma familia y direccion (ej. 3 CALL en acciones)
    "monto": 1.0,
    "expiracion": 1,
    "timeframe": 60,
    "ema_rapida": 9,
    "ema_lenta": 21,
    "rsi_periodo": 14,
    "rsi_bajo": 30,
    "rsi_alto": 70,
    "stop_loss": 20.0,
    "take_profit": 30.0,
    "proteger": 1,          # 1 = seguro de ganancias: si devuelve parte del pico, cobra y reinicia
    "proteger_desde": 2.0,  # se activa cuando la sesion llega a esta ganancia (USD)
    "proteger_pct": 0.35,   # devolver este % del pico dispara el cobro
    "proteger_pausa": 600,  # pausa (seg) despues de asegurar, antes de la nueva sesion
    "max_perdidas_seguidas": 8,
    "pausa_tras_perdidas": 60,
    "conf_umbral": 45,      # sesgo minimo (0-100) para que la Confluencia opere
    "simulacion": 1,        # 1 = todas las estrategias operan VIRTUAL en todos los mercados (solo mide)
    "puerta": 0,            # 1 = en demo solo operan las estrategias que GANAN en la simulacion
    "puerta_n": 150,        # operaciones simuladas minimas para aprobar una estrategia
    "puerta_wr": 0.53,      # acierto minimo en simulacion para operar en demo
    "puerta_p": 0.05,       # prob. maxima de que ese acierto sea suerte
    "ia_margen": 0.08,      # la IA solo opera si su probabilidad se aleja este tanto del 50%
    "orb_max": 100,         # ORB: riesgo maximo (0-100) para operar una senal
    "orb_rafaga": 20,       # ORB: riesgo maximo para entrar con rafaga completa
    "agresivo": 1,          # 1 = usa TODO el capital repartido entre todas las senales buenas, sin pausas
    "exposicion_max": 0.9,  # fraccion del saldo que puede estar invertida a la vez
    "agentes_min": 0,       # minimo de agentes (operaciones) trabajando a la vez si hay senales
    "relleno_por_mercado": 1,  # el relleno hasta agentes_min no pone mas de esto en un mismo mercado
    "monto_max_pct": 0.05,  # maximo por operacion, como fraccion del saldo (chico = muchas operaciones)
    "freno_pct": 0.5,       # freno de emergencia: se detiene si pierde esta fraccion del saldo inicial
    "regimen": 0,           # 1 = cerebro de regimen: a favor en mercados que tienden, rebote en los que revierten
    "reg_umbral": 0.10,     # autocorrelacion minima para considerar un regimen (|rho|)
    "router": 0,            # 1 = en cada mercado elige la estrategia con mejor acierto MEDIDO en ese mercado
    "ev_min": 0.0,          # valor esperado minimo (estimado) para operar
    "kelly": 1,             # 1 = monto segun la ventaja medida (criterio de Kelly fraccionado)
    "kelly_frac": 0.25,     # fraccion de Kelly (0.25 = conservador)
    "monto_max": 1.0,       # monto maximo por operacion (USD)
    "rafaga_max": 1,        # entradas en la MISMA senal cuando el mercado esta muy claro
    "claro_sesgo": 55,      # sesgo a favor minimo para considerar un mercado "claro"
    "max_por_mercado": 1,    # operaciones abiertas a la vez en un mismo mercado        # entradas en la MISMA senal cuando la confianza es muy alta
    "rafaga_ev": 0.10,      # valor esperado minimo para la rafaga completa (0.10 = +10% por operacion)
    "modo_facil": 1,        # 1 = todos los mercados compiten parejo y se opera en los MAS FACILES primero
    "consenso_min": 2,      # estrategias que deben coincidir (sin ninguna en contra) para crear una senal por consenso
    "ia_veto": 0,         # 1 = no se entra si la IA predice la vela en contra
    "ordenes_por_seg": 5,   # ordenes por segundo que acepta IQ Option (el resto se reintenta)
    "max_espera_lote": 12,  # segundos maximos reintentando ordenes de una misma vela
    "max_demora": 6,        # segundos maximos tras el cierre de vela para entrar (entradas tardias pierden)
    "estr_min_ops": 12,     # operaciones en vivo para juzgar una estrategia
    "estr_min_wr": 0.50,    # si en vivo acierta menos, se suspende 30 min
    "max_operaciones": 100000,
    "tendencia": 50,        # EMA de tendencia (0 = sin filtro)
    "operar_margen": 0,     # 1 = tambien forex/cripto/acciones con margen
    "apalancamiento": 10,
    "margen_sl": 50.0,      # stop loss % de la inversion
    "margen_tp": 60.0,      # take profit % de la inversion
    "margen_minutos": 5,    # cierre automatico tras N minutos
    "copytrading": 1,       # 1 = copiar a los mejores traders observados en vivo
    "copy_min_ops": 4,      # operaciones observadas minimas del trader
    "copy_min_wr": 0.65,    # acierto minimo del trader (0.65 = 65%)
    "copy_mercados": 15,    # mercados escuchados en vivo
    "adaptativo": 1,        # 1 = la arana se enoja, aprende y se vuelve mas exigente
    "furia_minima": 3,      # 3 = siempre furiosa: solo senales fuertes (0 = calmada)
    "modo_rapido": 1,       # 1 = tambien entra en continuaciones de tendencia (mas operaciones)
    "max_mercados": 1000,    # analizar TODOS los mercados disponibles
    "estrategia": "auto",   # auto = la mejor por mercado; o forzar una (ej. pro_signal = tu script)
    "solo_ganadores": 0,    # 0 = opera TODOS los mercados (el backtest solo elige la estrategia de cada uno)
    "bt_min_ops": 8,        # senales minimas en la validacion (30% final de las velas)
    "bt_min_wr": 0.55,      # acierto minimo en la validacion
    "bt_max_p": 0.005,      # prob. maxima de que el resultado sea pura suerte (test binomial)
    "cerrar_en_verde": 0,   # 1 = cerrar en verde en los ultimos segundos (IQ Option recompra por MENOS si falta mucho)
    "verde_max_seg": 20,    # solo vender si faltan estos segundos o menos
    "verde_umbral": 1.0,    # ventaja minima (en movimientos tipicos de 5 s) para cerrar
}


def nueva_sesion():
    return {"ganancia": 0.0, "operaciones": 0, "ganadas": 0, "perdidas": 0,
            "perdidas_seguidas": 0, "pausa_hasta": 0, "pico": 0.0}


state = {
    "iq": None, "broker": None, "email": None,
    "conectado": False, "esperando_2fa": False, "corriendo": False,
    "config": dict(DEFAULT_CONFIG), "sesion": nueva_sesion(),
    "ultima_senal": None, "abiertas": {}, "mercados": 0, "saldo": None,
    "escaneando": None, "bloqueados": {}, "senales": {}, "margen_fallos": 0,
    "feed": deque(maxlen=40), "grafico": None, "ciclo": {"i": 0, "n": 0},
    "furia": 3, "animo": "furiosa", "asegurado": 0.0, "cobros": 0, "aprendizaje": deque(maxlen=20), "copier": None,
    "abiertas_keys": {}, "dir_castigada": {},
    "backtest": {}, "pro_stats": None, "estr_suspendida": {}, "sesgo": {}, "votos": None,
    "sim_abiertas": [], "ia": None, "sim_feed": deque(maxlen=40),
    "orb_ultimo": None, "orb_hist": deque(maxlen=200),
    "verde": {"n": 0, "total": 0.0}, "bt_corriendo": False, "bt_progreso": None, "bt_ultimo": 0,
}
stop_event = threading.Event()
worker = None


# ---------------------------------------------------------------- operaciones
def vigilar(order_id, tipo, activo, direccion, cfg, info):
    br = state["broker"]
    margen = tipo not in ("binaria", "digital")
    dur = cfg["margen_minutos"] if margen else cfg["expiracion"]
    cerrar_en = time.time() + dur * 60
    fin = cerrar_en + 120
    g, cerrada = None, False
    while g is None and time.time() < fin:
        time.sleep(1)
        try:
            if tipo == "binaria":
                g = br.result_binary(order_id)
            else:
                g = br.result_margin(order_id)
            if margen and g is None and not cerrada and time.time() >= cerrar_en:
                pid = br.margin_position_id(order_id)
                if pid:
                    with api_lock:
                        br.close_margin(pid)
                    log(f"Cerrando {activo} (margen) por tiempo ({dur} min).")
                    cerrada = True
        except Exception:
            g = None
    if g is None:
        res_txt, g = "SIN DATO", 0.0
        log(f"No llego el resultado de {activo} (id {order_id}). Revisalo en IQ Option.", "warn")
    else:
        g = round(g, 2)
        res_txt = "GANADA" if g > 0 else ("PERDIDA" if g < 0 else "EMPATE")
    with stats_lock:
        s = state["sesion"]
        s["operaciones"] += 1
        s["ganancia"] = round(s["ganancia"] + g, 2)
        s["pico"] = max(s.get("pico", 0.0), s["ganancia"])
        if g > 0:
            s["ganadas"] += 1
            s["perdidas_seguidas"] = 0
        elif g < 0:
            s["perdidas"] += 1
            s["perdidas_seguidas"] += 1
        state["abiertas"].pop(order_id, None)
        total = s["ganancia"]
    log(f"Resultado {activo} {direccion.upper()}: {res_txt} ({g:+.2f} USD). Sesion {total:+.2f}",
        "ok" if g > 0 else ("err" if g < 0 else "info"))
    origen = ("copia: " + info["copia"]) if info.get("copia") else "escaner"
    with db() as con:
        con.execute(
            "INSERT INTO trades(fecha,activo,direccion,monto,expiracion,resultado,ganancia,rsi,origen,estrategia,demora)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), activo, direccion, cfg["monto"],
             cfg["expiracion"], res_txt, g, info.get("rsi"), origen, info.get("estr"), info.get("demora")))
    aprender(state["abiertas_keys"].pop(order_id, None), activo, direccion, g, info)


def aprender(key, activo, direccion, g, info):
    """La arana se enoja con las perdidas y ajusta su forma de operar."""
    if not state["config"]["adaptativo"]:
        return
    nota = None
    piso = int(state["config"].get("furia_minima", 0))
    if g < 0:
        state["furia"] = min(3, state["furia"] + 1)
        nota = f"Perdio en {activo}. Furia nivel {state['furia']}: exige senales mas fuertes."
    elif g > 0:
        state["furia"] = max(piso, state["furia"] - 1)
    state["animo"] = ("furiosa" if state["furia"] >= 2 else "enojada" if state["furia"] == 1
                      else "feliz" if g > 0 else "tranquila")
    # memoria por activo: si un mercado le va mal, lo evita una hora
    with db() as con:
        r = con.execute("SELECT COUNT(*) n, SUM(resultado='GANADA') w FROM "
                        "(SELECT resultado FROM trades WHERE activo=? ORDER BY id DESC LIMIT 6)", (activo,)).fetchone()
        rd = con.execute("SELECT COUNT(*) n, SUM(resultado='GANADA') w FROM "
                         "(SELECT resultado FROM trades WHERE direccion=? AND origen='escaner' ORDER BY id DESC LIMIT 8)",
                         (direccion,)).fetchone()
    if key and r["n"] >= 3 and (r["w"] or 0) / r["n"] < 0.34:
        state["bloqueados"][key] = time.time() + 3600
        nota = f"Aprendio: {activo} le va mal ({r['w'] or 0}/{r['n']}). Lo evita 1 hora."
    if rd["n"] >= 6 and (rd["w"] or 0) / rd["n"] < 0.35:
        state["dir_castigada"][direccion] = time.time() + 1800
        nota = f"Aprendio: las {direccion.upper()} van mal ({rd['w'] or 0}/{rd['n']}). Las exige el doble 30 min."
    estr = info.get("estr")
    if estr:
        with db() as con:
            re_ = con.execute("SELECT COUNT(*) n, SUM(resultado='GANADA') w FROM "
                              "(SELECT resultado FROM trades WHERE estrategia=? AND resultado IN ('GANADA','PERDIDA') "
                              "ORDER BY id DESC LIMIT 30)", (estr,)).fetchone()
        c = state["config"]
        if re_["n"] >= c["estr_min_ops"] and (re_["w"] or 0) / re_["n"] < c["estr_min_wr"]                 and state["estr_suspendida"].get(estr, 0) < time.time():
            state["estr_suspendida"][estr] = time.time() + 1800
            nota = (f"Aprendio: la estrategia {NOMBRES.get(estr, estr)} pierde en vivo "
                    f"({re_['w'] or 0}/{re_['n']}). La suspende 30 min.")
    if nota:
        state["aprendizaje"].appendleft({"t": datetime.now().strftime("%H:%M:%S"), "msg": nota})
        log("🕷️ " + nota, "warn")


def abrir(key, direccion, cfg, info):
    br = state["broker"]
    es_margen = key.startswith("M:")
    activo = key[2:] if es_margen else key
    with api_lock:
        br.ensure_practice()
        if es_margen:
            tipo = br.margin[activo]["tipo"]
            ok, ref = br.buy_margin(tipo, activo, direccion, cfg["monto"], cfg["apalancamiento"],
                                    cfg["margen_sl"], cfg["margen_tp"])
        else:
            tipo = "binaria"
            ok, ref = br.buy_binary(cfg["monto"], activo, direccion, cfg["expiracion"])
    if not ok:
        state["bloqueados"][key] = time.time() + 900
        log(f"{activo} no disponible ({ref}). Se omite 15 min.", "warn")
        if es_margen and "sin respuesta" in str(ref):
            state["margen_fallos"] += 1
            if state["margen_fallos"] >= 3:
                state["config"]["operar_margen"] = 0
                log("IQ Option no responde a ordenes con margen desde esta API. Margen desactivado.", "err")
        return False
    if es_margen:
        state["margen_fallos"] = 0
        activo = f"{activo} (margen x{cfg['apalancamiento']})"
    with stats_lock:
        dur_s = (cfg["margen_minutos"] if es_margen else cfg["expiracion"]) * 60
        vence = time.time() + dur_s
        if not es_margen:
            try:
                from iqoptionapi.expiration import get_expiration_time
                vence, _ = get_expiration_time(int(br.raw.timesync.server_timestamp), cfg["expiracion"])
            except Exception:
                pass
        state["abiertas_keys"][ref] = key
        state["abiertas"][ref] = {"id": ref, "activo": activo, "key": key, "copia": info.get("copia"),
                                  "conf": info.get("conf"), "rafaga": info.get("rafaga"), "entrada_n": info.get("entrada_n"),
                                  "orb": info.get("orb"), "orb_det": info.get("orb_det"),
                                                  "estr": info.get("tipo"), "direccion": direccion, "tipo": tipo,
                                  "monto": cfg["monto"], "hora": datetime.now().strftime("%H:%M:%S"),
                                  "entrada": info.get("precio"), "actual": info.get("precio"), "va": "igual",
                                  "inicio": time.time(), "vence": vence}
    dur = f"{cfg['margen_minutos']}m max" if es_margen else f"{cfg['expiracion']}m"
    log(f"ABIERTA {tipo}: {direccion.upper()} {activo} ${cfg['monto']} / {dur} (id {ref})", "ok")
    threading.Thread(target=vigilar, args=(ref, tipo, activo, direccion, cfg, info), daemon=True).start()
    return True


def _registrar_apertura(ref, key, direccion, cfg, info, tipo, es_margen=False):
    br = state["broker"]
    activo = key[2:] if es_margen else key
    if es_margen:
        activo = f"{activo} (margen x{cfg['apalancamiento']})"
    with stats_lock:
        vence = time.time() + (cfg["margen_minutos"] if es_margen else cfg["expiracion"]) * 60
        if not es_margen:
            try:
                from iqoptionapi.expiration import get_expiration_time
                vence, _ = get_expiration_time(int(br.raw.timesync.server_timestamp), cfg["expiracion"])
            except Exception:
                pass
        state["abiertas_keys"][ref] = key
        state["abiertas"][ref] = {"id": ref, "activo": activo, "key": key, "copia": info.get("copia"),
                                  "conf": info.get("conf"), "rafaga": info.get("rafaga"), "entrada_n": info.get("entrada_n"),
                                  "orb": info.get("orb"), "orb_det": info.get("orb_det"),
                                  "estr": info.get("tipo"), "direccion": direccion, "tipo": tipo,
                                  "monto": cfg["monto"], "hora": datetime.now().strftime("%H:%M:%S"),
                                  "entrada": info.get("precio"), "actual": info.get("precio"), "va": "igual",
                                  "inicio": time.time(), "vence": vence}
    threading.Thread(target=vigilar, args=(ref, tipo, activo, direccion, cfg, info), daemon=True).start()
    return activo


def repartir_capital(lote, cfg):
    """Reparte el capital disponible entre TODAS las senales de la vela, segun su ventaja (Kelly).
    Nunca pone todo en una sola operacion: cada una tiene un tope (monto_max_pct del saldo)."""
    br = state["broker"]
    saldo = state.get("saldo") or 0
    abierto = sum(a["monto"] for a in list(state["abiertas"].values()))
    presupuesto = saldo * cfg.get("exposicion_max", 1.0) - abierto
    minimo = float(cfg["monto"])
    if presupuesto < minimo:
        log(f"Capital ya invertido ({abierto:.2f} de {saldo:.2f}). Espera a que cierren operaciones.", "info")
        return []
    pesos = []
    for k, d, i in lote:
        pr = i.get("wr_est", 0.5)
        pay = (br.assets.get(k) or {}).get("payout") or 0.8
        f = (pr * pay - (1 - pr)) / pay
        pesos.append(max(0.01, f) * (1 + 0.25 * min(2.0, max(0.0, i.get("vel", 1) - 1))))
    # si no alcanza para todas con el minimo, se quedan las de mayor peso
    # modo_facil: el lote ya viene ordenado del mas facil al mas dificil; se respeta ese orden
    orden = list(range(len(lote))) if cfg.get("modo_facil") else sorted(range(len(lote)), key=lambda x: -pesos[x])
    maxn = int(presupuesto // minimo)
    orden = orden[:maxn]
    total = sum(pesos[x] for x in orden) or 1
    tope = max(minimo, min(float(cfg.get("monto_max", 2.0)), saldo * cfg.get("monto_max_pct", 0.25)))
    extra = presupuesto - minimo * len(orden)      # lo que sobra despues de dar el minimo a cada una
    out = []
    for x in orden:
        k, d, i = lote[x]
        m = round(min(tope, minimo + extra * pesos[x] / total), 2)
        out.append((k, d, dict(i, monto=m)))
    usado = sum(x[2]["monto"] for x in out)
    log(f"💼 Capital repartido: {usado:.2f} de {saldo:.2f} USD en {len(out)} operaciones "
        f"({usado / saldo * 100 if saldo else 0:.0f}% del saldo).", "ok")
    return out


def abrir_lote(lote, cfg):
    """Abre todas las operaciones de la vela A LA VEZ: se envian juntas y se esperan juntas."""
    br = state["broker"]
    binarias = [(k, d, i) for k, d, i in lote if not k.startswith("M:")]
    for k, d, i in lote:
        if k.startswith("M:"):
            abrir(k, d, cfg, i)
    if not binarias:
        return
    # IQ Option limita cuantas ordenes acepta por segundo: se mandan en tandas y las que rechaza
    # por velocidad se reintentan en la tanda siguiente (no se bloquea el mercado por eso).
    t0 = time.time()
    tanda = max(1, int(cfg.get("ordenes_por_seg", 5)))
    cola, hechas, abiertas_ok = list(binarias), [], 0
    while cola and not stop_event.is_set() and time.time() - t0 < float(cfg.get("max_espera_lote", 12)):
        envio, cola = cola[:tanda], cola[tanda:]
        t_ola = time.time()
        with api_lock:
            br.ensure_practice()
            res = br.buy_binary_lote([(i.get("monto", cfg["monto"]), k, d, cfg["expiracion"]) for k, d, i in envio])
        for (k, d, i), (ok, ref) in zip(envio, res):
            if ok:
                _registrar_apertura(ref, k, d, dict(cfg, monto=i.get("monto", cfg["monto"])), i, "binaria")
                abiertas_ok += 1
                hechas.append((k, d, i))
            elif "too many" in str(ref).lower() or "sin respuesta" in str(ref):
                cola.append((k, d, i))   # limite de velocidad: se reintenta
            else:
                state["bloqueados"][k] = time.time() + 900
                log(f"{k} no disponible ({ref}). Se omite 15 min.", "warn")
        if cola:
            stop_event.wait(max(0.0, 1.05 - (time.time() - t_ola)))
    if cola:
        log(f"{len(cola)} ordenes no entraron a tiempo por el limite de velocidad de IQ Option.", "warn")
    ms = round((time.time() - t0) * 1000)
    if abiertas_ok:
        log(f"🚀 {abiertas_ok} operaciones abiertas en {ms} ms (tandas de {tanda}/s): "
            + ", ".join(f"{d.upper()} {k} ${i.get('monto', cfg['monto'])}" for k, d, i in hechas)[:400], "ok")


def seguro_disparado(cfg):
    s = state["sesion"]
    pico = s.get("pico", 0.0)
    return (cfg.get("proteger") and pico >= cfg.get("proteger_desde", 2.0)
            and s["ganancia"] <= round(pico * (1 - cfg.get("proteger_pct", 0.35)), 2))


def stop_efectivo(cfg):
    if cfg.get("agresivo"):
        ini = state["sesion"].get("saldo_ini") or state.get("saldo") or 0
        return max(abs(cfg["stop_loss"]), ini * cfg.get("freno_pct", 0.5))
    return abs(cfg["stop_loss"])


def limite(cfg):
    s = state["sesion"]
    if cfg.get("agresivo"):
        if s["ganancia"] <= -stop_efectivo(cfg):
            return f"Freno de emergencia: perdio {abs(s['ganancia']):.2f} USD ({cfg['freno_pct'] * 100:.0f}% del saldo inicial)", True
        return None, False
    if seguro_disparado(cfg):
        return "Seguro de ganancias: cobrando lo ganado", False
    riesgo = sum(a["monto"] for a in list(state["abiertas"].values()))
    if s["ganancia"] <= -abs(cfg["stop_loss"]):
        return f"Stop loss alcanzado ({s['ganancia']:+.2f} USD)", True
    if s["ganancia"] >= abs(cfg["take_profit"]):
        return f"Take profit alcanzado ({s['ganancia']:+.2f} USD)", True
    if s["operaciones"] + len(state["abiertas"]) >= cfg["max_operaciones"]:
        return "Maximo de operaciones alcanzado", True
    if s["ganancia"] - riesgo - cfg["monto"] < -abs(cfg["stop_loss"]):
        return "Riesgo abierto llegaria al stop loss", False
    return None, False


def p_suerte(w, n):
    """Probabilidad de acertar w o mas de n por puro azar (moneda 50/50)."""
    if n <= 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(w, n + 1)) / 2 ** n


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


def backtest_mercado(br, nombre, cfg, payout):
    """Prueba las 5 estrategias en ~1000 velas reales. Elige con el 70% y valida con el 30% restante."""
    with api_lock:
        velas = br.candles(nombre, 60, 1000, timeout=5)
    if not velas or len(velas) < 300:
        return None
    velas = velas[:-1]
    extra = state["furia"] * 3 if cfg["adaptativo"] else 0
    corte = int(len(velas) * 0.7)
    pay = payout or 0.8
    mejor = None
    # rendimiento de tu script en TODAS las velas (informativo)
    pw, pl = _simular(velas, ESTRATEGIAS["pro_signal"], cfg, extra, 130, len(velas) - 1)
    forzada = cfg.get("estrategia", "auto")
    candidatas = ESTRATEGIAS if forzada not in ESTRATEGIAS else {forzada: ESTRATEGIAS[forzada]}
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
        return {"n": 0, "w": 0, "wr": 0, "ev": -1, "estr": None, "t": time.time(), "pro": [pw, pl]}
    w, l = _simular(velas, ESTRATEGIAS[mejor["estr"]], cfg, extra, corte, len(velas) - 1)
    n = w + l
    wr = w / n if n else 0
    return {"estr": mejor["estr"], "n": n, "w": w, "wr": round(wr, 3), "ev": round(wr * pay - (1 - wr), 3),
            "wr_ent": round(mejor["wr_ent"], 3), "n_ent": mejor["n_ent"], "t": time.time(), "pro": [pw, pl],
            "p": round(p_suerte(w + round(mejor["wr_ent"] * mejor["n_ent"]), n + mejor["n_ent"]), 5)}


_POOL = None


def _pool():
    global _POOL
    if _POOL is None:
        import os
        from concurrent.futures import ProcessPoolExecutor
        _POOL = ProcessPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 2) - 1)))
    return _POOL


_POOL_VIVO = None
NUCLEOS = max(2, min(6, (__import__("os").cpu_count() or 2)))


def _pool_vivo():
    """Procesos dedicados al analisis en vivo (separados del backtest para no hacer cola)."""
    global _POOL_VIVO
    if _POOL_VIVO is None:
        from concurrent.futures import ProcessPoolExecutor
        _POOL_VIVO = ProcessPoolExecutor(max_workers=NUCLEOS)
    return _POOL_VIVO


def correr_backtest(cfg, max_mercados=1000):
    """Backtest de todos los mercados. Descarga velas aqui y calcula en procesos aparte."""
    import bt_worker
    from concurrent.futures import as_completed
    br = state["broker"]
    if not br or state.get("bt_corriendo"):
        return
    state["bt_corriendo"] = True
    try:
        lista = sorted([k for k, v in br.assets.items()
                        if v["abierto"] and (v["payout"] or 0) >= cfg["min_payout"]],
                       key=lambda k: -(br.assets[k]["payout"] or 0))[:max_mercados]
        log(f"🧪 Backtest: probando {len(ESTRATEGIAS)} estrategias en {len(lista)} mercados "
            "(~1000 velas reales cada uno, en procesos aparte)...")
        extra = state["furia"] * 3 if cfg["adaptativo"] else 0
        t0 = time.time()
        while not state.get("streams_ok") and time.time() - t0 < 240 and not stop_event.is_set():
            state["bt_progreso"] = {"i": 0, "n": len(lista), "k": "esperando que el escaner conecte todo"}
            time.sleep(2)
        futuros = {}
        for i, k in enumerate(lista):
            if stop_event.is_set():
                break
            state["bt_progreso"] = {"i": i + 1, "n": len(lista), "k": k}
            # no ocupar el canal con IQ Option en los primeros segundos de cada vela (momento de entrar)
            while time.time() % 60 < 12 and not stop_event.is_set():
                time.sleep(0.5)
            with api_lock:
                velas = br.candles(k, 60, 1000, timeout=5)
            if velas and len(velas) >= 300:
                futuros[_pool().submit(bt_worker.evaluar, velas[:-1], dict(cfg), extra, br.assets[k]["payout"])] = k
            time.sleep(0.05)   # deja respirar al escaner
        Xtr, ytr, Xva, yva = [], [], [], []
        for f in as_completed(futuros):
            try:
                r = f.result()
                r["t"] = time.time()
                (a, b), (c, d) = r.pop("ia", (([], []), ([], [])))
                Xtr += a
                ytr += b
                Xva += c
                yva += d
                state["backtest"][futuros[f]] = r
            except Exception as e:
                log(f"Backtest {futuros[f]}: {e}", "warn")
        if len(Xtr) > 500 and len(Xva) > 200:
            log(f"🤖 Entrenando IA con {len(Xtr):,} ejemplos reales de {len(futuros)} mercados...")
            try:
                m = _pool().submit(ia.entrenar, Xtr, ytr, Xva, yva, 4, 0.05, 1e-3,
                                   cfg.get("ia_margen", 0.08)).result()
                ia.MODELO = m
                state["ia"] = {"acc_ent": round(m["acc_ent"], 3), "acc_val": round(m["acc_val"], 3),
                               "n_val": m["n_val"], "acc_seg": round(m["acc_seg"], 3), "n_seg": m["n_seg"],
                               "n_ent": m["n_ent"], "top": [[k, round(v, 3)] for k, v in m["top"]],
                               "t": datetime.now().strftime("%H:%M")}
                log(f"🤖 IA entrenada. Acierto en velas NO vistas: {m['acc_val'] * 100:.1f}% ({m['n_val']:,}); "
                    f"cuando esta segura: {m['acc_seg'] * 100:.1f}% ({m['n_seg']:,})",
                    "ok" if m["acc_seg"] >= 0.55 else "warn")
            except Exception as e:
                log(f"IA: no se pudo entrenar ({e})", "warn")
        buenos = ganadores(cfg)
        bt = state["backtest"]
        pw = sum(r.get("pro", [0, 0])[0] for r in bt.values())
        pl = sum(r.get("pro", [0, 0])[1] for r in bt.values())
        if pw + pl:
            wr = pw / (pw + pl)
            state["pro_stats"] = {"w": pw, "l": pl, "wr": round(wr, 3), "mercados": len(bt)}
        top = ", ".join(f"{k} {int(bt[k]['wr'] * 100)}% ({NOMBRES[bt[k]['estr']]})" for k in buenos[:5])
        usadas = {}
        for r in bt.values():
            if r.get("estr"):
                usadas[r["estr"]] = usadas.get(r["estr"], 0) + 1
        resumen = ", ".join(f"{NOMBRES[e]}: {n}" for e, n in sorted(usadas.items(), key=lambda x: -x[1]))
        log(f"🧪 Backtest listo en {len(bt)} mercados. Estrategia asignada -> {resumen}", "ok")
        if buenos:
            log(f"🏆 Con ventaja estadistica: {top}", "ok")
    finally:
        state["bt_corriendo"] = False
        state["bt_progreso"] = None
        state["bt_ultimo"] = time.time()


def correr_estudio(cfg, n_mercados=60, tfs=(60, 120, 300)):
    """Estudio del script PRO SIGNAL con velas reales: temporalidad x vencimiento x forma de entrar."""
    import bt_worker
    br = state["broker"]
    if not br or state.get("estudio_corriendo"):
        return
    state["estudio_corriendo"] = True
    try:
        lista = sorted([k for k, v in br.assets.items() if v["abierto"] and (v["payout"] or 0) >= cfg["min_payout"]],
                       key=lambda k: -(br.assets[k]["payout"] or 0))[:n_mercados]
        log(f"🔬 Estudio de tu script: {len(lista)} mercados x velas de {', '.join(str(t // 60) + 'm' for t in tfs)} "
            "(~1000 velas reales cada uno)...")
        futuros = {}
        for tf in tfs:
            for k in lista:
                if stop_event.is_set():
                    break
                while time.time() % 60 < 10 and not stop_event.is_set():
                    time.sleep(0.5)
                with api_lock:
                    velas = br.candles(k, tf, 1000, timeout=5)
                if velas and len(velas) > 100:
                    futuros[_pool().submit(bt_worker.estudio_script, velas[:-1])] = tf
                state["estudio_prog"] = f"{tf // 60}m · {k}"
                time.sleep(0.05)
        agg = {}
        for f, tf in futuros.items():
            try:
                for (modo, venc), (w, n) in f.result().items():
                    r = agg.setdefault((tf, modo, venc), [0, 0])
                    r[0] += w
                    r[1] += n
            except Exception:
                pass
        filas = []
        for (tf, modo, venc), (w, n) in sorted(agg.items()):
            if n:
                filas.append({"tf": tf, "modo": modo, "venc": venc, "w": w, "n": n, "wr": round(w / n, 4),
                              "p": round(p_suerte(w, n), 5) if n < 1500 else (0.0 if w / n > 0.53 else 1.0)})
        state["estudio"] = {"t": datetime.now().strftime("%H:%M"), "filas": filas, "mercados": len(lista)}
        mejor = max(filas, key=lambda r: r["wr"]) if filas else None
        for r in sorted(filas, key=lambda r: -r["wr"])[:6]:
            log(f"🔬 velas {r['tf'] // 60}m · {r['modo']} · vence en {r['venc']} vela(s): "
                f"{r['w']}/{r['n']} = {r['wr'] * 100:.1f}%", "ok" if r["wr"] >= 0.55 else "info")
        if mejor:
            log(f"🔬 Mejor combinacion: velas {mejor['tf'] // 60}m, {mejor['modo']}, vencimiento {mejor['venc']} vela(s) "
                f"-> {mejor['wr'] * 100:.1f}% en {mejor['n']:,} operaciones medidas.", "ok" if mejor["wr"] >= 0.55 else "warn")
    finally:
        state["estudio_corriendo"] = False
        state["estudio_prog"] = None


def ganadores(cfg):
    bt = state["backtest"]
    # n / wr / ev son de la VALIDACION (velas que la estrategia no vio al elegirse)
    ok = [k for k, r in bt.items()
          if r.get("estr") and r["n"] >= cfg["bt_min_ops"] and r["wr"] >= cfg["bt_min_wr"] and r["ev"] > 0
          and r.get("p", 1) <= cfg.get("bt_max_p", 0.005)]
    return sorted(ok, key=lambda k: -bt[k]["ev"])


def candidatos(cfg):
    br = state["broker"]
    ahora = time.time()
    pedidos = [a.upper() for a in cfg["activos"]]
    todos = "TODOS" in pedidos
    bin_ = {k: v for k, v in br.assets.items()
            if v["abierto"] and (v["payout"] is None or v["payout"] >= cfg["min_payout"])
            and (todos or k.upper() in pedidos)}
    out = sorted(bin_, key=lambda k: -(bin_[k]["payout"] or 0))
    if cfg["operar_margen"]:
        out += ["M:" + k for k, v in br.margin.items() if v["abierto"] and (todos or k.upper() in pedidos)]
    out = [k for k in out if state["bloqueados"].get(k, 0) < ahora]
    if cfg.get("solo_ganadores"):
        g = set(ganadores(cfg))
        out = sorted([k for k in out if k in g], key=lambda k: -state["backtest"][k]["ev"])
    return out[:max(1, int(cfg.get("max_mercados", 12)))]


def mapa_mercados():
    """Lista para el tablero visual: todos los mercados, abiertos y cerrados."""
    br = state["broker"]
    if not br:
        return []
    ahora = time.time()
    abiertas = {a.get("key") for a in state["abiertas"].values()}
    with db() as con:
        pnl = {r["activo"]: (r["g"], r["n"]) for r in con.execute(
            "SELECT activo, SUM(ganancia) g, COUNT(*) n FROM trades GROUP BY activo")}
    out = []
    sel = set(candidatos(state["config"]))
    items = [(k, v, "binaria") for k, v in br.assets.items()]
    items += [("M:" + k, v, "margen") for k, v in br.margin.items()]
    for key, v, modo in items:
        nombre = key[2:] if key.startswith("M:") else key
        etiqueta = f"{nombre} (margen x{state['config']['apalancamiento']})" if modo == "margen" else nombre
        g, n = pnl.get(etiqueta, (0, 0))
        payout_ok = v.get("payout") is None or v.get("payout", 1) >= state["config"]["min_payout"]
        sg = state["sesgo"].get(key)
        if key in abiertas:
            est = "operando"
        elif not v["abierto"]:
            est = "cerrado"
        elif state["bloqueados"].get(key, 0) > ahora:
            est = "bloqueado"
        elif modo == "margen" and not state["config"]["operar_margen"]:
            est = "cerrado"
        elif not payout_ok:
            est = "bajo_payout"
        elif key not in sel:
            est = "reserva"
        else:
            est = "activo"
        out.append({"k": key, "n": nombre, "cat": v["cat"], "m": modo, "e": est,
                    "p": round(v["payout"] * 100) if v.get("payout") else None,
                    "s": state["senales"].get(key), "g": round(g or 0, 2), "o": n,
                    "bt": (lambda r: [round(r["wr"] * 100), r["n"]] if r else None)(state["backtest"].get(key)),
                    "sg": sg})
    orden = {"operando": 0, "activo": 1, "reserva": 2, "bloqueado": 3, "bajo_payout": 4, "cerrado": 5}
    out.sort(key=lambda x: (x["cat"], orden[x["e"]], -abs(x.get("sg") or 0), x["n"]))
    return out


def actualizar_abiertas(br):
    """Precio en vivo de cada operacion abierta; la cierra en verde si conviene."""
    cfg = state["config"]
    a_vender = []
    for ref, a in list(state["abiertas"].items()):
        nombre = a["key"][2:] if a["key"].startswith("M:") else a["key"]
        # precio EN VIVO desde el streaming (sin pedir nada a IQ Option: no frena al escaner)
        v = br.stream_candles(nombre, int(cfg["timeframe"]), max_age=30)
        if not v:
            continue
        a["actual"] = v[-1]["close"]
        if not a.get("entrada"):
            a["entrada"] = v[-1]["close"]
            continue
        diff = a["actual"] - a["entrada"]
        sgn = 1 if a["direccion"] == "call" else -1
        a["va"] = "gana" if diff * sgn > 0 else ("pierde" if diff else "igual")
        # movimiento tipico de 5 s estimado desde el rango de las velas de 1 min (~ rango / sqrt(12))
        rg = [x.get("max", x["close"]) - x.get("min", x["close"]) for x in v[-21:-1]]
        vol = (sum(rg) / len(rg)) / 3.46 if rg else 0
        a["ventaja"] = round(diff * sgn / vol, 2) if vol else 0
        quedan = a["vence"] - time.time()
        if (cfg["cerrar_en_verde"] and not a.get("vendida") and a["va"] == "gana" and not a["key"].startswith("M:")
                and a["ventaja"] >= cfg["verde_umbral"] and 4 < quedan <= cfg.get("verde_max_seg", 20)):
            a["vendida"] = True
            a_vender.append((ref, a, int(quedan)))
    # ---- todas las que van en verde se cierran JUNTAS con una sola orden
    if a_vender:
        try:
            with api_lock:
                res = br.sell_binary_lote([r for r, _, _ in a_vender])
            v_ok, total = 0, 0.0
            for ref, a, quedan in a_vender:
                ok, monto = res.get(ref, (False, None))
                if ok:
                    a["estado"] = "cerrada en verde"
                    v_ok += 1
                    if isinstance(monto, (int, float)):
                        total += monto
                        a["asegurado"] = monto
            if v_ok:
                st = state["verde"]
                st["n"] += v_ok
                st["total"] = round(st["total"] + total, 2)
                log(f"💚 {v_ok} operaciones cerradas EN VERDE a la vez: resultado real {total:+.2f} USD "
                    f"(acumulado del experimento: {st['n']} cierres, {st['total']:+.2f} USD)", "ok" if total >= 0 else "warn")
            if v_ok < len(a_vender):
                log(f"{len(a_vender) - v_ok} no se pudieron cerrar antes; siguen hasta el vencimiento.", "warn")
        except Exception as e:
            log(f"Error al cerrar en verde: {e}", "warn")


def registrar_escaneo(key, nombre, closes, info, d, cfg, velas=None):
    state["senales"][key] = info.get("tendencia")
    hora = datetime.now().strftime("%H:%M:%S")
    state["ultima_senal"] = {"activo": nombre, "senal": d, **info, "hora": hora}
    state["feed"].appendleft({"t": hora, "k": key, "n": nombre, "rsi": info.get("rsi"),
                              "tend": info.get("tendencia"), "sen": d})
    tail = 60
    state["grafico"] = {
        "k": key, "n": nombre, "c": closes[-tail:],
        "f": ema(closes, cfg["ema_rapida"])[-tail:], "s": ema(closes, cfg["ema_lenta"])[-tail:],
        "t": ema(closes, cfg["tendencia"])[-tail:] if cfg["tendencia"] else [],
        "rsi": info.get("rsi"), "sen": d, "tend": info.get("tendencia"), "estr": info.get("tipo"),
        "v": [[x.get("open", x["close"]), x.get("max", x["close"]), x.get("min", x["close"]), x["close"]]
              for x in (velas or [])[-tail:]],
    }


def cat_de(key):
    br = state["broker"]
    if key.startswith("M:"):
        c = (br.margin.get(key[2:]) or {}).get("cat", "?")
    else:
        c = (br.assets.get(key) or {}).get("cat", "?")
    c = c.replace(" OTC", "")
    return "Acciones/Indices" if c in ("Acciones", "Indices", "Acciones/CFD") else c


def correlacionada(key, direccion):
    """True si ya hay otra operacion abierta en la misma familia de mercados y direccion."""
    c = cat_de(key)
    n = sum(1 for a in list(state["abiertas"].values()) if cat_de(a["key"]) == c and a["direccion"] == direccion)
    return n >= int(state["config"].get("max_por_familia", 1))


def copiar(cp, cfg, s):
    """Copia en tiempo real a traders con buen historial observado."""
    try:
        nuevas = cp.tick()
    except Exception as e:
        log(f"Copytrading: {e}", "warn")
        return
    for deal in nuevas:
        if not cp.es_copiable(deal["uid"], cfg["copy_min_ops"], cfg["copy_min_wr"]):
            continue
        if deal["oid"] in cp.copiados:
            continue
        motivo, detener = limite(cfg)
        if detener or motivo or s["pausa_hasta"] or len(state["abiertas"]) >= cfg["max_simultaneas"]:
            return
        key = deal["activo"]
        if key not in state["broker"].assets or not state["broker"].assets[key]["abierto"]:
            continue
        if state["bloqueados"].get(key, 0) > time.time():
            continue
        if any(a.get("key") == key for a in state["abiertas"].values()) or correlacionada(key, deal["dir"]):
            continue
        cp.copiados.add(deal["oid"])
        t = cp.traders[deal["uid"]]
        minutos = max(1, min(5, round((deal["vence"] - time.time()) / 60)))
        c2 = dict(cfg, expiracion=minutos)
        info = {"rsi": None, "precio": None, "copia": f"{t['nombre']} ({t['w']}/{t['n']})"}
        with api_lock:
            v = state["broker"].candles(key, 5, 2, timeout=3)
        if v:
            info["precio"] = v[-1]["close"]
        log(f"👥 Copiando a {t['nombre']} ({t['w']}/{t['n']} aciertos): {deal['dir'].upper()} {key} {minutos}m", "ok")
        abrir(key, deal["dir"], c2, info)


def suscriptor(br, streams, streams_fail, tf):
    """Conecta en tiempo real los mercados elegidos, uno a uno, sin frenar al escaner."""
    while not stop_event.is_set():
        try:
            lista = candidatos(dict(state["config"]))
        except Exception:
            lista = []
        pendientes = [k for k in lista
                      if ((k[2:] if k.startswith("M:") else k), tf) not in streams
                      and time.time() - streams_fail.get(((k[2:] if k.startswith("M:") else k), tf), 0) > 900]
        if not pendientes:
            stop_event.wait(3)
            continue
        for key in pendientes:
            if stop_event.is_set():
                break
            while time.time() % tf < 8 and not stop_event.is_set():   # el cierre de vela es para operar
                time.sleep(0.3)
            nombre = key[2:] if key.startswith("M:") else key
            with api_lock:
                ok = br.stream_on(nombre, tf)
            if ok:
                streams.add((nombre, tf))
            else:
                streams_fail[(nombre, tf)] = time.time()
            time.sleep(0.02)


def bucle_bot():
    piso = int(state["config"].get("furia_minima", 0))
    state["furia"] = max(state["furia"], piso)
    if state["furia"] >= 2:
        state["animo"] = "furiosa"
    log("Bot iniciado en cuenta DEMO. La arana sale FURIOSA a cazar." if state["furia"] >= 2
        else "Bot iniciado en cuenta DEMO. La arana sale a escanear.", "ok")
    br = state["broker"]
    ultima_vela, ultimo_refresh, ultimo_monitor, ultimo_copy = {}, 0, 0, 0
    streams, streams_fail, ultimo_poll, rot, vel = set(), {}, {}, 0, deque()
    aprobadas, aprob_t, sim_cache, mejor_sim, sim_merc = set(), 0, {}, "tendencia", {}
    sus_hilo = [None]
    if state["copier"] is None or state["copier"].br is not br:
        state["copier"] = CopyTrader(br, api_lock, log)
    cp = state["copier"]
    while not stop_event.is_set():
        cfg = dict(state["config"])
        try:
            motivo, detener = limite(cfg)
            if detener and not state["abiertas"]:
                log(motivo + ". Bot detenido.", "warn")
                break
            s = state["sesion"]
            if not cfg.get("agresivo") and seguro_disparado(cfg) and not state["abiertas"]:
                cobro = s["ganancia"]
                if cobro > 0:
                    state["asegurado"] = round(state["asegurado"] + cobro, 2)
                    state["cobros"] += 1
                    log(f"💰 GANANCIA ASEGURADA: +{cobro:.2f} USD (el pico fue +{s['pico']:.2f}). "
                        f"Total asegurado hoy: +{state['asegurado']:.2f}. Pausa de {cfg['proteger_pausa'] // 60} min "
                        "y nueva sesion.", "ok")
                else:
                    log(f"🛡 El seguro freno nuevas entradas en +{s['pico']:.2f}, pero las operaciones que ya estaban "
                        f"abiertas cerraron en {cobro:+.2f}. No hubo ganancia que asegurar. Pausa de "
                        f"{cfg['proteger_pausa'] // 60} min y nueva sesion.", "warn")
                state["sesion"] = nueva_sesion()
                state["sesion"]["pausa_hasta"] = time.time() + cfg["proteger_pausa"]
                s = state["sesion"]
            if cfg.get("agresivo"):
                s["perdidas_seguidas"], s["pausa_hasta"] = 0, 0
            if s["perdidas_seguidas"] >= cfg["max_perdidas_seguidas"] and not s["pausa_hasta"]:
                s["pausa_hasta"] = time.time() + cfg["pausa_tras_perdidas"]
                log(f"{s['perdidas_seguidas']} perdidas seguidas: pausa de {cfg['pausa_tras_perdidas']}s "
                    "(sigue escaneando sin operar).", "warn")
            if s["pausa_hasta"] and time.time() >= s["pausa_hasta"]:
                s["pausa_hasta"], s["perdidas_seguidas"] = 0, 0
                log("Fin de la pausa, vuelve a operar.")

            if time.time() - ultimo_refresh > 600:
                with api_lock:
                    br.refresh_assets()
                    if cfg["operar_margen"]:
                        n = len(br.refresh_margin())
                        if n:
                            log(f"Instrumentos con margen: {n}")
                ultimo_refresh = time.time()
                state["mercados"] = len(candidatos(cfg))
                if cfg["copytrading"]:
                    top = [k for k in candidatos(cfg) if not k.startswith("M:")][:int(cfg["copy_mercados"])]
                    cp.subscribe(top)
                log(f"Mercados abiertos con payout >= {int(cfg['min_payout']*100)}%: {state['mercados']}")

            if (not state["bt_corriendo"]
                    and time.time() - state["bt_ultimo"] > 1200 and br.assets):
                state["bt_corriendo"] = True   # se marca antes de lanzar para no duplicar
                state["bt_ultimo"] = time.time()

                def _bt(c=dict(cfg)):
                    state["bt_corriendo"] = False
                    correr_backtest(c)
                threading.Thread(target=_bt, daemon=True).start()
            tf = int(cfg["timeframe"])
            lista = candidatos(cfg)
            # la conexion de mercados la hace un hilo aparte: el escaner NUNCA se detiene
            if not sus_hilo[0] or not sus_hilo[0].is_alive():
                sus_hilo[0] = threading.Thread(target=suscriptor, args=(br, streams, streams_fail, tf), daemon=True)
                sus_hilo[0].start()
            fallidos = sum(1 for k in streams_fail if time.time() - streams_fail[k] < 900)
            state["streams_ok"] = len(streams) + fallidos >= len(lista)
            t_ciclo = time.time()
            evaluados = 0
            sim_cola = []
            pendientes = []
            if cfg["simulacion"]:
                resolver_sim(br, tf)
                if time.time() - aprob_t > 10:
                    sim_cache = stats_sim()
                    sim_merc = stats_sim_mercado()
                    aprobadas, aprob_t = set(promovidas(cfg, sim_cache)), time.time()
                    vivas = {e: r for e, r in sim_cache.items() if r["n"] >= 100 and e in ESTRATEGIAS
                             and state["estr_suspendida"].get(e, 0) < time.time()}
                    mejor_sim = max(vivas, key=lambda e: vivas[e]["w"] / vivas[e]["n"]) if vivas else "tendencia"
            else:
                aprobadas = set()
            with db() as con:
                vivo = {r["e"]: (r["w"] or 0, r["n"]) for r in con.execute(
                    "SELECT estrategia e, COUNT(*) n, SUM(resultado='GANADA') w FROM "
                    "(SELECT estrategia, resultado FROM trades WHERE estrategia IS NOT NULL "
                    "AND resultado IN ('GANADA','PERDIDA') ORDER BY id DESC LIMIT 300) GROUP BY estrategia")}
            # ---- FASE A: recolectar (desde memoria, milisegundos) todos los mercados a analizar
            jobs = []
            ahora_ = time.time()
            castig = [dd for dd in ("call", "put") if state["dir_castigada"].get(dd, 0) > ahora_]
            extra = state["furia"] * 3 if cfg["adaptativo"] else 0
            abiertas_k = {}
            for a_ in list(state["abiertas"].values()):
                abiertas_k[a_.get("key")] = abiertas_k.get(a_.get("key"), 0) + 1
            for key in lista:
                if stop_event.is_set():
                    break
                if abiertas_k.get(key, 0) >= int(cfg.get("max_por_mercado", 6)):
                    continue
                nombre = key[2:] if key.startswith("M:") else key
                velas = br.stream_candles(nombre, tf)
                if velas is None:
                    if (nombre, tf) in streams and time.time() - ultimo_poll.get(key, 0) > 60:
                        ultimo_poll[key] = time.time()
                        streams.discard((nombre, tf))
                    continue
                if len(velas) < 30:
                    continue
                evaluados += 1
                cerradas = velas[:-1]
                nueva_vela = ultima_vela.get(key) != cerradas[-1]["from"]
                visible = key == lista[rot % len(lista)]
                if not nueva_vela and not visible:
                    continue
                estr = (state["backtest"].get(key) or {}).get("estr") or mejor_sim
                if state["estr_suspendida"].get(estr, 0) > ahora_:
                    estr = next((e for e in ("reversion", "tendencia", "rechazo", "impulso", "agotamiento", "pro_signal")
                                 if state["estr_suspendida"].get(e, 0) < ahora_), estr)
                ultima_vela[key] = cerradas[-1]["from"]
                jobs.append({"key": key, "nombre": nombre, "estr": estr, "extra": extra, "castig": castig,
                             "v": cerradas[-121:], "precio": velas[-1]["close"], "cierre": cerradas[-1]["from"] + tf,
                             "nueva": nueva_vela, "visible": visible, "velas": velas})

            # ---- FASE B: analisis SIMULTANEO de todos los mercados con vela nueva, en todos los nucleos
            nuevos = [j for j in jobs if j["nueva"]]
            resultados = {}
            sim_on = bool(cfg["simulacion"])
            if len(nuevos) >= 6:
                t_an = time.time()
                limpio = lambda j: {k: v for k, v in j.items() if k != "velas"}
                trozos = [nuevos[i::NUCLEOS] for i in range(NUCLEOS)]
                try:
                    futs = [_pool_vivo().submit(vivo_worker.analizar_lote, [limpio(j) for j in t], dict(cfg),
                                                ia.MODELO, sim_on) for t in trozos if t]
                    for f in futs:
                        for r in f.result(timeout=15):
                            resultados[r["key"]] = r
                    state["analisis"] = {"n": len(nuevos), "ms": round((time.time() - t_an) * 1000),
                                         "nucleos": len(futs), "t": datetime.now().strftime("%H:%M:%S")}
                except Exception as e:
                    log(f"Analisis paralelo no disponible ({e}); se hace en el proceso principal.", "warn")
            for j in jobs:
                if j["key"] not in resultados:
                    jj = {k: v for k, v in j.items() if k != "velas"}
                    resultados[j["key"]] = vivo_worker.analizar_mercado(jj, cfg, ia.MODELO, sim_on and j["nueva"])

            if nuevos:
                cnt = {"tendencia": 0, "rebote": 0, "aleatorio": 0}
                for j in nuevos:
                    rr = resultados.get(j["key"]) or {}
                    cnt[rr.get("reg", "aleatorio")] = cnt.get(rr.get("reg", "aleatorio"), 0) + 1
                state["regimenes"] = cnt
            # ---- FASE C: aplicar resultados
            for j in jobs:
                r = resultados[j["key"]]
                key, nombre, info, d = j["key"], j["nombre"], r["info"], r["d"]
                estr = info["estr"]
                state["sesgo"][key] = r["sesgo"]
                if j["visible"] or (d and j["nueva"]):
                    votos = list(r["votos"])
                    if info.get("ia_p") is not None:
                        votos.append(("IA", round((info["ia_p"] - 0.5) * 4, 2), f"{info['ia_p'] * 100:.0f}% sube"))
                    votos.append(("Regimen", 0, f"{r.get('reg')} (autocorr. {r.get('rho', 0):+.2f})"))
                    state["votos"] = {"k": key, "n": nombre, "sesgo": r["sesgo"], "regimen": r.get("reg") or r["regimen"],
                                      "votos": votos}
                info["precio"] = j["precio"]
                fresca = time.time() - j["cierre"] < cfg.get("max_demora", 6)
                if sim_on and j["nueva"] and fresca and not key.startswith("M:"):
                    sim_cola.append((nombre, key, r["sims"], j["precio"], j["cierre"], r.get("reg")))
                    if cfg.get("router") and r["sims"]:
                        # ROUTER: de todas las estrategias que dieron senal aqui, la de mejor acierto MEDIDO en este mercado
                        cands = []
                        reg = r.get("reg", "aleatorio")
                        permitidas = None
                        if cfg.get("regimen"):
                            permitidas = (vivo_worker.A_FAVOR if reg == "tendencia" else
                                          vivo_worker.CONTRARIAS if reg == "rebote" else ())
                        for en, dd in r["sims"]:
                            if state["estr_suspendida"].get(en, 0) > time.time():
                                continue
                            if permitidas is not None and en not in permitidas:
                                continue
                            wr_e, n_e = estimar_wr(nombre, en, sim_cache, sim_merc)
                            cands.append((wr_e, n_e, en, dd))
                        if cands:
                            wr_e, n_e, en, dd = max(cands)
                            pay_k = (br.assets.get(key) or {}).get("payout") or 0.8
                            ev_k = wr_e * pay_k - (1 - wr_e)
                            if ev_k >= cfg.get("ev_min", 0.0):
                                estr, d = en, dd
                                info["tipo"], info["estr"] = NOMBRES.get(en, en), en
                                info["wr_router"], info["n_router"] = round(wr_e, 3), n_e
                            else:
                                d = None
                        else:
                            d = None   # ninguna estrategia coherente con el regimen de este mercado
                    if cfg.get("puerta", 0):
                        ap = next(((en, dd) for en, dd in r["sims"] if en in aprobadas), None)
                        if ap:
                            estr, d = ap
                            info["tipo"], info["estr"] = NOMBRES[estr], estr
                        else:
                            d = None
                if d and cfg.get("regimen"):
                    reg = r.get("reg", "aleatorio")
                    ok_reg = (info.get("estr") in vivo_worker.A_FAVOR if reg == "tendencia" else
                              info.get("estr") in vivo_worker.CONTRARIAS if reg == "rebote" else False)
                    if not ok_reg:
                        d = None
                if cfg.get("modo_facil") and r["sims"] and not key.startswith("M:"):
                    # CONSENSO: cuantas estrategias (de todas) ven la misma direccion en este mercado
                    vivas_s = [dd for en, dd in r["sims"] if state["estr_suspendida"].get(en, 0) < time.time()]
                    n_c, n_p = vivas_s.count("call"), vivas_s.count("put")
                    if d is None and max(n_c, n_p) >= int(cfg.get("consenso_min", 2)) and min(n_c, n_p) == 0:
                        d = "call" if n_c > n_p else "put"
                        info["tipo"], info["estr"] = f"Consenso de {max(n_c, n_p)} estrategias", "consenso"
                    if d:
                        info["consenso"] = (n_c - n_p) if d == "call" else (n_p - n_c)
                operable = d and j["nueva"] and fresca
                if j["visible"] or operable:
                    state["escaneando"] = key
                    closes = [x["close"] for x in j["velas"][:-1]]
                    registrar_escaneo(key, nombre, closes, info, d if operable else None, cfg, j["velas"])
                if operable:
                    rg = [max(1e-12, x.get("max", x["close"]) - x.get("min", x["close"])) for x in j["v"][-23:]]
                    info["vel"] = round((sum(rg[-3:]) / 3) / (sum(rg[:-3]) / max(1, len(rg) - 3)), 2) if len(rg) > 5 else 1.0
                    ev, wr = confianza(key, estr, vivo)
                    if info.get("wr_router") is not None:
                        wr = info["wr_router"]
                        ev = round(wr * ((br.assets.get(key) or {}).get("payout") or 0.8) - (1 - wr), 3)
                    info["conf"], info["ev"] = round(wr * 100), ev
                    pendientes.append((ev, key, nombre, d, info, j["cierre"], j["v"], wr))
            # ---- abrir las senales de esta vela: primero las de MAYOR confianza
            puntuadas, rechazadas, vetadas = [], 0, 0
            for ev, key, nombre, d, info, cierre, vv, wr in pendientes:
                ia_p = None
                if ia.MODELO is not None:
                    x = ia.rasgos(vv)
                    if x:
                        ia_p = ia.predecir(ia.MODELO, x)
                pay = (br.assets.get(key) or {}).get("payout") or 0.8
                st_e = sim_cache.get(info.get("estr"))
                if info.get("wr_router") is not None:
                    wr = info["wr_router"]
                elif st_e and st_e["n"] >= 100:
                    wr = (st_e["w"] + 10) / (st_e["n"] + 20)
                info["wr_est"] = wr
                contraria = info.get("estr") in ("reversion", "rechazo", "agotamiento")
                riesgo, detalle = orb.puntuar(d, info.get("sesgo", 0), ia_p, wr, vv, pay, contraria)
                info["orb"], info["orb_det"] = riesgo, detalle
                state["orb_hist"].appendleft({"t": datetime.now().strftime("%H:%M:%S"), "n": nombre, "d": d,
                                              "orb": riesgo, "ok": riesgo <= cfg["orb_max"]})
                if riesgo > cfg["orb_max"]:
                    rechazadas += 1
                    continue
                if cfg.get("ia_veto") and ia_p is not None and (ia_p < 0.5 if d == "call" else ia_p > 0.5):
                    vetadas += 1   # la IA cree que la proxima vela va en contra
                    continue
                # FACILIDAD: menos riesgo ORB, mas estrategias de acuerdo y la IA mas segura = mas facil
                info["facil"] = round(riesgo - 6 * info.get("consenso", 0)
                                      - (abs(ia_p - 0.5) * 100 if ia_p is not None else 0), 1)
                if ia_p is not None:
                    info["ia_p"] = round(ia_p, 3)
                puntuadas.append((riesgo, ev, key, nombre, d, info, cierre))
            if pendientes:
                state["orb_ultimo"] = {"t": datetime.now().strftime("%H:%M:%S"), "ok": len(puntuadas),
                                       "no": rechazadas}
                if rechazadas:
                    log(f"🔮 ORB: {len(puntuadas)} senales de bajo riesgo, {rechazadas} descartadas por riesgo alto "
                        f"(> {cfg['orb_max']}).")
            if vetadas:
                log(f"🤖 IA: veto {vetadas} senales (predice la vela en contra).")
            if cfg.get("modo_facil"):
                # TODOS los mercados compiten parejo: primero los mas faciles de esta vela
                puntuadas.sort(key=lambda x: (x[5].get("facil", x[0]), -x[1]))
                if puntuadas:
                    log(f"🎯 {len(puntuadas)} mercados faciles en esta vela; se opera en orden de facilidad "
                        f"hasta donde alcance el capital.", "ok")
            elif cfg.get("agresivo"):
                # primero menor riesgo (por tramos de 10), luego los mercados que se mueven MAS RAPIDO
                puntuadas.sort(key=lambda x: (x[0] // 10, -x[5].get("vel", 1), -x[1]))
            else:
                puntuadas.sort(key=lambda x: (x[0], -x[1]))
            lote, fam_lote = [], {}
            for riesgo, ev, key, nombre, d, info, cierre in puntuadas:
                if stop_event.is_set():
                    break
                demora = time.time() - cierre
                if demora > cfg.get("max_demora", 6):
                    break
                motivo, detener = limite(cfg)
                libres = cfg["max_simultaneas"] - len(state["abiertas"]) - len(lote)
                riesgo_lote = sum(x[2].get("monto", cfg["monto"]) for x in lote) + cfg.get("monto_max", cfg["monto"])
                if detener or motivo or s["pausa_hasta"] or libres <= 0:
                    break
                if not cfg.get("agresivo") and \
                        s["ganancia"] - sum(a["monto"] for a in list(state["abiertas"].values())) - riesgo_lote \
                        < -abs(cfg["stop_loss"]):
                    break
                ya = sum(1 for a in list(state["abiertas"].values())
                         if cat_de(a["key"]) == cat_de(key) and a["direccion"] == d) + fam_lote.get((cat_de(key), d), 0)
                if ya >= int(cfg.get("max_por_familia", 1)):
                    log(f"Senal {d.upper()} en {nombre} omitida: ya hay {cfg['max_por_familia']} {d.upper()} abiertas "
                        f"en {cat_de(key)} (mercados que se mueven juntos).")
                    continue
                tope = max(1, int(cfg.get("rafaga_max", 1)))
                a_favor = info.get("sesgo", 0) if d == "call" else -info.get("sesgo", 0)
                contraria = info.get("estr") in ("reversion", "rechazo", "agotamiento")
                claro = cfg.get("claro_sesgo", 55)
                if (a_favor >= claro + 20 or (contraria and riesgo <= 15)) and riesgo <= 25:
                    n_ent, info["claridad"] = tope, "MUY CLARO"
                elif (a_favor >= claro or (contraria and riesgo <= 25)) and riesgo <= 35:
                    n_ent, info["claridad"] = min(tope, 3), "CLARO"
                else:
                    n_ent, info["claridad"] = 1, "normal"
                ya_m = sum(1 for a_ in list(state["abiertas"].values()) if a_.get("key") == key) + \
                    sum(1 for x in lote if x[0] == key)
                n_ent = max(0, min(n_ent, int(cfg.get("max_por_mercado", 6)) - ya_m))
                if n_ent <= 0:
                    continue
                n_ent = min(n_ent, libres)
                info["demora"] = round(demora, 1)
                info["rafaga"] = n_ent
                tag = f" 🎯 {info['claridad']}: x{n_ent} entradas" if n_ent > 1 else ""
                log(f"⚡ Senal {d.upper()} en {nombre} a {demora:.1f}s | ORB riesgo {riesgo} | {info.get('tipo')} | "
                    f"confianza {info['conf']}% "
                    f"| valor esperado {ev * 100:+.1f}%{tag}", "ok" if n_ent > 1 else "info")
                pay_o = (br.assets.get(key) or {}).get("payout") or 0.8
                monto_o = monto_kelly(info.get("wr_est", 0.5), pay_o, cfg)
                info["monto"] = monto_o
                for jn in range(n_ent):
                    lote.append((key, d, dict(info, entrada_n=jn + 1)))
                fam_lote[(cat_de(key), d)] = fam_lote.get((cat_de(key), d), 0) + n_ent
            # ---- minimo de agentes: si hay pocas senales, mas entradas en las mas claras de esta vela
            falta = int(cfg.get("agentes_min", 0)) - len(state["abiertas"]) - len(lote)
            if lote and falta > 0:
                unicas, vistos = [], set()
                for k_, d_, i_ in lote:
                    if k_ not in vistos:
                        vistos.add(k_)
                        unicas.append((k_, d_, i_))
                por_merc = {}
                for a_ in list(state["abiertas"].values()):
                    por_merc[a_.get("key")] = por_merc.get(a_.get("key"), 0) + 1
                for k_, _, _ in lote:
                    por_merc[k_] = por_merc.get(k_, 0) + 1
                i, intentos = 0, 0
                while falta > 0 and intentos < len(unicas) * 12:
                    k_, d_, i_ = unicas[i % len(unicas)]
                    if por_merc.get(k_, 0) < min(int(cfg.get("max_por_mercado", 10)), int(cfg.get("relleno_por_mercado", 3))):
                        por_merc[k_] = por_merc.get(k_, 0) + 1
                        lote.append((k_, d_, dict(i_, entrada_n=por_merc[k_])))
                        falta -= 1
                    i += 1
                    intentos += 1
                log(f"🕷️ Despliegue: {len(lote)} agentes nuevos en {len(unicas)} mercados "
                    f"(objetivo {cfg['agentes_min']} trabajando a la vez).", "ok")
            if lote and cfg.get("agresivo"):
                lote = repartir_capital(lote, cfg)
            if lote:
                abrir_lote(lote, cfg)
            # ---- simulacion de TODAS las estrategias (despues de las entradas reales, para no demorarlas)
            for nombre_s, key_s, sims_s, precio_s, vela_act, reg_s in sim_cola:
                pay = (br.assets.get(key_s) or {}).get("payout") or 0.8
                for en, dd in sims_s:
                    if dd:
                        state["sim_abiertas"].append({"nombre": nombre_s, "estr": en, "dir": dd, "pay": pay,
                                                      "entrada": precio_s, "vela": vela_act, "vence": vela_act + tf,
                                                      "reg": reg_s})
            rot += 1
            state["ciclo"] = {"i": (rot % max(1, len(lista))) + 1, "n": len(lista)}
            dt = time.time() - t_ciclo
            vel.append((time.time(), evaluados))
            while vel and time.time() - vel[0][0] > 5:
                vel.popleft()
            state["velocidad"] = {"evals_seg": round(sum(e for _, e in vel) / 5, 1),
                                  "ms_ciclo": round(dt * 1000, 1), "streams": len(streams), "total": len(lista),
                                  "fallidos": sum(1 for t in streams_fail.values() if time.time() - t < 900),
                                  "ticks": br.ticks}
            if state["abiertas"] and time.time() - ultimo_monitor > 1:
                actualizar_abiertas(br)
                ultimo_monitor = time.time()
            if cfg["copytrading"] and time.time() - ultimo_copy > 1.5:
                ultimo_copy = time.time()
                copiar(cp, cfg, s)
            if not lista:
                stop_event.wait(5)
            stop_event.wait(0.15)   # ~6 pasadas completas por segundo
        except RuntimeError as e:
            log(str(e), "err")
            break
        except Exception as e:
            log(f"Error: {e}", "err")
            try:
                if not state["iq"].check_connect():
                    log("Reconectando...", "warn")
                    with api_lock:
                        state["iq"].connect()
                        br.install_tap()
                        streams.clear()
                        br.ensure_practice()
            except Exception as e2:
                log(f"Fallo al reconectar: {e2}", "err")
            stop_event.wait(10)
    state["corriendo"] = False
    log("Bot detenido.")


# ---------------------------------------------------------------- API HTTP local
@app.before_request
def auth():
    if request.headers.get("X-Bot-Token") != TOKEN:
        return jsonify({"ok": False, "error": "token invalido"}), 401


def resp(ok=True, **kw):
    return jsonify({"ok": ok, **kw})


@app.post("/login")
def login():
    if IQ_Option is None:
        return resp(False, error="Libreria iqoptionapi no instalada. Ejecuta instalar.bat")
    body = request.get_json(force=True)
    email, password = body.get("email", "").strip(), body.get("password", "")
    if not email or not password:
        return resp(False, error="Correo y contrasena son obligatorios")
    iq = IQ_Option(email, password)
    ok, reason = iq.connect()
    if not ok and reason == "2FA":
        state.update(iq=iq, email=email, esperando_2fa=True)
        return resp(False, requiere_2fa=True, error="Ingresa el codigo SMS de verificacion")
    if not ok:
        return resp(False, error=f"No se pudo iniciar sesion: {reason}")
    return _post_login(iq, email)


@app.post("/login2fa")
def login2fa():
    if not state["esperando_2fa"] or not state["iq"]:
        return resp(False, error="No hay verificacion pendiente")
    code = request.get_json(force=True).get("codigo", "").strip()
    ok, reason = state["iq"].connect_2fa(code)
    if not ok:
        return resp(False, error=f"Codigo invalido: {reason}")
    return _post_login(state["iq"], state["email"])


def _post_login(iq, email):
    br = Broker(iq)
    with api_lock:
        br.ensure_practice()
        try:
            n = len(br.refresh_assets())
            n += len(br.refresh_margin())
        except Exception as e:
            n = 0
            log(f"No se pudo cargar la lista de activos: {e}", "warn")
        state["saldo"] = br.balance()
    state.update(iq=iq, broker=br, email=email, conectado=True, esperando_2fa=False)
    log(f"Sesion iniciada como {email} (cuenta DEMO). Activos disponibles: {n}", "ok")
    return resp(True, saldo=state["saldo"])


@app.post("/logout")
def logout():
    stop_event.set()
    if worker and worker.is_alive():
        worker.join(timeout=5)
    state.update(iq=None, broker=None, email=None, conectado=False, corriendo=False)
    log("Sesion cerrada.")
    return resp(True)


@app.post("/start")
def start():
    global worker
    if not state["conectado"]:
        return resp(False, error="Primero inicia sesion")
    if state["corriendo"]:
        return resp(True)
    state["sesion"] = nueva_sesion()
    state["sesion"]["saldo_ini"] = state.get("saldo") or 0
    stop_event.clear()
    state["corriendo"] = True
    worker = threading.Thread(target=bucle_bot, daemon=True)
    worker.start()
    return resp(True)


@app.post("/estudio")
def estudio_now():
    if not state["conectado"]:
        return resp(False, error="Primero inicia sesion")
    if not state.get("estudio_corriendo"):
        threading.Thread(target=correr_estudio, args=(dict(state["config"]),), daemon=True).start()
    return resp(True)


@app.post("/backtest")
def backtest_now():
    if not state["conectado"]:
        return resp(False, error="Primero inicia sesion")
    if state["bt_corriendo"]:
        return resp(True)
    threading.Thread(target=correr_backtest, args=(dict(state["config"]),), daemon=True).start()
    return resp(True)


@app.post("/stop")
def stop():
    stop_event.set()
    log("Deteniendo bot (las operaciones abiertas terminan solas en IQ Option)...")
    return resp(True)


@app.route("/config", methods=["GET", "POST"])
def config():
    if request.method == "POST":
        body = request.get_json(force=True)
        cfg = dict(state["config"])
        for k, v in body.items():
            if k not in DEFAULT_CONFIG:
                continue
            if k == "estrategia":
                cfg[k] = str(v) if str(v) in ESTRATEGIAS or v == "auto" else "auto"
                continue
            if k == "activos":
                v = [a.strip().upper() for a in (v if isinstance(v, list) else str(v).split(",")) if a.strip()] or ["TODOS"]
            else:
                try:
                    v = type(DEFAULT_CONFIG[k])(float(v))
                except (TypeError, ValueError):
                    return resp(False, error=f"Valor invalido para {k}")
                if v < 0 and k not in ("ev_min",):
                    return resp(False, error=f"{k} no puede ser negativo")
            cfg[k] = v
        if cfg["min_payout"] > 1:
            cfg["min_payout"] = cfg["min_payout"] / 100
        cambio_estr = cfg.get("estrategia") != state["config"].get("estrategia")
        state["config"] = cfg
        if cambio_estr and state["conectado"] and not state["bt_corriendo"]:
            state["backtest"] = {}
            threading.Thread(target=correr_backtest, args=(dict(cfg),), daemon=True).start()
        piso = int(cfg.get("furia_minima", 0))
        state["furia"] = piso if piso > state["furia"] else min(state["furia"], max(piso, 0)) if piso == 0 else state["furia"]
        state["animo"] = "furiosa" if state["furia"] >= 2 else "enojada" if state["furia"] == 1 else "tranquila"
        log("Configuracion actualizada.")
    return resp(True, config=state["config"])


def confianza(key, estr, vivo):
    """Estima el acierto de una senal combinando backtest (entrenamiento + validacion) y resultados en vivo.
    Usa un 'prior' de 50% con peso 20 para no confiar de mas en pocas operaciones."""
    br = state["broker"]
    pay = ((br.assets.get(key) or {}).get("payout") or 0.8) if not key.startswith("M:") else 0.8
    r = state["backtest"].get(key) or {}
    w = n = 0.0
    if r.get("estr") == estr:
        w += r.get("w", 0) + r.get("wr_ent", 0) * r.get("n_ent", 0)
        n += r.get("n", 0) + r.get("n_ent", 0)
    lw, ln = vivo.get(estr, (0, 0))
    w, n = w + lw, n + ln
    wr = (w + 10) / (n + 20)
    return round(wr * pay - (1 - wr), 3), round(wr, 3)


def entradas_por_confianza(ev, cfg):
    tope = max(1, int(cfg.get("rafaga_max", 1)))
    if ev >= cfg.get("rafaga_ev", 0.10):
        return tope
    if ev >= cfg.get("rafaga_ev", 0.10) / 2:
        return max(1, min(tope, 3))
    if ev >= cfg.get("rafaga_ev", 0.10) / 5:
        return max(1, min(tope, 2))
    return 1


def stats_sim():
    """Acierto de cada estrategia en simulacion (todas las senales, todos los mercados)."""
    out = {}
    try:
        with db() as con:
            for r in con.execute("SELECT estrategia e, COUNT(*) n, SUM(resultado='GANADA') w, "
                                 "ROUND(SUM(ganancia),2) g FROM sim WHERE resultado IN ('GANADA','PERDIDA') "
                                 "GROUP BY estrategia"):
                out[r["e"]] = {"n": r["n"], "w": r["w"] or 0, "g": r["g"] or 0}
    except Exception:
        pass
    return out


def stats_sim_mercado():
    """Acierto de cada estrategia EN CADA MERCADO (simulacion)."""
    out = {}
    try:
        with db() as con:
            for r in con.execute("SELECT activo a, estrategia e, COUNT(*) n, SUM(resultado='GANADA') w FROM sim "
                                 "WHERE resultado IN ('GANADA','PERDIDA') GROUP BY activo, estrategia"):
                out[(r["a"], r["e"])] = (r["w"] or 0, r["n"])
    except Exception:
        pass
    return out


def estimar_wr(nombre, estr, sim_glob, sim_merc):
    """Estimacion jerarquica (no se deja enganar por rachas cortas):
    1) acierto global de la estrategia, encogido hacia 50% (peso 50)
    2) acierto en ESTE mercado, encogido hacia el global (peso 40)"""
    g = sim_glob.get(estr) or {"w": 0, "n": 0}
    p_glob = (g["w"] + 25) / (g["n"] + 50)
    w, n = sim_merc.get((nombre, estr), (0, 0))
    return (w + 40 * p_glob) / (n + 40), n


def monto_kelly(wr, pay, cfg):
    """Monto por criterio de Kelly fraccionado, acotado entre el monto minimo y el maximo."""
    base = float(cfg["monto"])
    if not cfg.get("kelly"):
        return base
    f = (wr * pay - (1 - wr)) / pay
    saldo = state.get("saldo") or 0
    m = saldo * max(0.0, f) * cfg.get("kelly_frac", 0.25)
    return round(max(base, min(float(cfg.get("monto_max", 5.0)), m)), 2)


def promovidas(cfg, st=None):
    """Estrategias que ganaron el derecho a operar en demo."""
    st = st if st is not None else stats_sim()
    ok = []
    for e, r in st.items():
        if r["n"] >= cfg["puerta_n"] and r["w"] / r["n"] >= cfg["puerta_wr"]                 and p_suerte(r["w"], r["n"]) < cfg.get("puerta_p", 0.05):
            ok.append(e)
    return ok


def resolver_sim(br, tf):
    """Cierra las operaciones virtuales cuya vela ya termino, con el precio real de cierre."""
    ahora = time.time()
    pend, filas = [], []
    for t in state["sim_abiertas"]:
        if ahora < t["vence"] + 1.5:
            pend.append(t)
            continue
        v = br.stream_candles(t["nombre"], tf, max_age=120) or []
        vela = next((x for x in v if int(x["from"]) == int(t["vela"])), None)
        if not vela:
            continue
        sal = vela["close"]
        if sal == t["entrada"]:
            res, g = "EMPATE", 0.0
        elif (sal > t["entrada"]) == (t["dir"] == "call"):
            res, g = "GANADA", round(t["pay"], 2)
        else:
            res, g = "PERDIDA", -1.0
        filas.append((datetime.now().strftime("%Y-%m-%d %H:%M:%S"), t["nombre"], t["estr"], t["dir"],
                      t["entrada"], sal, res, t["pay"], g, t.get("reg")))
    state["sim_abiertas"] = pend
    if filas:
        with db() as con:
            con.executemany("INSERT INTO sim(fecha,activo,estrategia,direccion,entrada,salida,resultado,payout,ganancia,"
                            "regimen) VALUES(?,?,?,?,?,?,?,?,?,?)", filas)
        w = sum(1 for f in filas if f[6] == "GANADA")
        l = sum(1 for f in filas if f[6] == "PERDIDA")
        state["sim_feed"].appendleft({"t": datetime.now().strftime("%H:%M:%S"), "n": len(filas), "w": w, "l": l})


def estadisticas_estrategias():
    out = []
    try:
        with db() as con:
            rows = con.execute("SELECT estrategia e, COUNT(*) n, SUM(resultado='GANADA') w, ROUND(SUM(ganancia),2) g "
                               "FROM trades WHERE estrategia IS NOT NULL GROUP BY estrategia").fetchall()
        for r in rows:
            out.append({"e": r["e"], "nombre": NOMBRES.get(r["e"], r["e"]), "n": r["n"], "w": r["w"] or 0,
                        "g": r["g"], "susp": state["estr_suspendida"].get(r["e"], 0) > time.time()})
    except Exception:
        pass
    return out


def modulos_estado():
    v = state.get("velocidad") or {}
    ahora = time.time()
    bloq = sum(1 for t in state["bloqueados"].values() if t > ahora)
    susp = sum(1 for t in state["estr_suspendida"].values() if t > ahora)
    fam = len({cat_de(a["key"]) for a in list(state["abiertas"].values())}) if state["broker"] else 0
    s = state["sesion"]
    o = state["orb_ultimo"]
    return [
        {"n": "RADAR", "ok": bool(v.get("streams")), "t": f"{v.get('streams', 0)}/{v.get('total', 0)} mercados · {v.get('evals_seg', 0)} eval/s"},
        {"n": "MULTINUCLEO", "ok": bool(state.get("analisis")),
         "t": (f"{state['analisis']['n']} mercados a la vez en {state['analisis']['ms']} ms · {state['analisis']['nucleos']} nucleos"
               if state.get("analisis") else f"{NUCLEOS} nucleos listos")},
        {"n": "ORB", "ok": True, "t": (f"riesgo max {state['config']['orb_max']} · ult. vela {o['ok']}✔ {o['no']}✖" if o
                                       else f"riesgo max {state['config']['orb_max']}")},
        {"n": "IA", "ok": ia.MODELO is not None, "t": (f"{state['ia']['acc_val'] * 100:.1f}% en velas no vistas" if state["ia"]
                                                       else "entrenando…")},
        {"n": "SHIELD", "ok": True, "t": f"{bloq} mercados bloqueados · {susp} estrategias suspendidas"},
        {"n": "CARTOGRAPHER", "ok": True, "t": f"max {state['config']['max_por_familia']} por familia · {fam} familias abiertas"},
        {"n": "GUARD", "ok": not s.get("pausa_hasta"),
         "t": (f"agresivo · invertido {sum(a['monto'] for a in list(state['abiertas'].values())):.2f} · freno a -{stop_efectivo(state['config']):.2f}"
               if state["config"].get("agresivo") else
               f"pico +{s.get('pico', 0):.2f} · asegurado +{state['asegurado']:.2f}" if state["config"]["proteger"] else "seguro apagado")},
    ]


def precios_vivos():
    """Precio en vivo y cambio de cada mercado en streaming (datos reales, desde memoria)."""
    br = state["broker"]
    if not br or not state["corriendo"]:
        return {}
    tf = int(state["config"]["timeframe"])
    out = {}
    try:
        for key in candidatos(state["config"]):
            nombre = key[2:] if key.startswith("M:") else key
            v = br.stream_candles(nombre, tf, max_age=30)
            if v and len(v) >= 2:
                p, prev = v[-1]["close"], v[-2]["close"]
                out[key] = [p, round((p - prev) / prev * 100, 4) if prev else 0]
    except Exception:
        pass
    return out


_ultimo_saldo = [0]


@app.get("/status")
def status():
    # saldo sin bloquear: solo si el websocket esta libre
    if state["conectado"] and time.time() - _ultimo_saldo[0] > 10 and api_lock.acquire(timeout=0.2):
        try:
            b = state["broker"].balance(timeout=4)
            if b is not None:
                state["saldo"] = b
        except Exception:
            pass
        finally:
            api_lock.release()
            _ultimo_saldo[0] = time.time()
    with db() as con:
        trades = [dict(r) for r in con.execute("SELECT * FROM trades ORDER BY id DESC LIMIT 50")]
        tot = con.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(ganancia),0) g, SUM(resultado='GANADA') w FROM trades").fetchone()
    return resp(
        True, libreria=IQ_Option is not None, conectado=state["conectado"], email=state["email"],
        corriendo=state["corriendo"], modo="PRACTICE (DEMO)", saldo=state["saldo"],
        sesion=state["sesion"], ultima_senal=state["ultima_senal"], config=state["config"],
        abiertas=list(state["abiertas"].values()), mercados=state["mercados"], trades=trades,
        mapa=mapa_mercados(), escaneando=state["escaneando"], feed=list(state["feed"])[:25],
        ws=(lambda b: {"nombres": dict(b.ws_names.most_common(25)), "muestras": list(b.live_samples)}
            if b else None)(state["broker"]),
        velocidad=state.get("velocidad"), precios=precios_vivos(),
        asegurado=state["asegurado"], cobros=state["cobros"], verde=state["verde"],
        analisis=state.get("analisis"),
        estudio={"datos": state.get("estudio"), "corriendo": bool(state.get("estudio_corriendo")),
                 "prog": state.get("estudio_prog")},
        orb={"ultimo": state["orb_ultimo"], "hist": list(state["orb_hist"])[:12], "max": state["config"]["orb_max"]},
        modulos=modulos_estado(),
        backtest={"progreso": state["bt_progreso"], "corriendo": state["bt_corriendo"],
                  "ganadores": [dict(k=k, estr_n=NOMBRES.get(state["backtest"][k]["estr"], ""), **state["backtest"][k])
                                for k in ganadores(state["config"])][:20],
                  "probados": len(state["backtest"]), "pro": state["pro_stats"]},
        estrategias=estadisticas_estrategias(), votos=state["votos"],
        regimenes=state.get("regimenes"),
        claros=sorted(([k, v] for k, v in list(state["sesgo"].items()) if abs(v) >= state["config"].get("claro_sesgo", 55)),
                      key=lambda x: -abs(x[1]))[:14],
        sim=(lambda st: {"activo": bool(state["config"]["simulacion"]), "abiertas": len(state["sim_abiertas"]),
                         "aprobadas": promovidas(state["config"], st),
                         "por_estr": [dict(e=e, nombre=NOMBRES.get(e, e), **r)
                                      for e, r in sorted(st.items(), key=lambda x: -(x[1]["w"] / max(1, x[1]["n"])))],
                         "feed": list(state["sim_feed"])[:10]})(stats_sim()),
        ia=state["ia"],
        radar=(lambda v: {"sube": sum(1 for x in v if x >= 25), "baja": sum(1 for x in v if x <= -25),
                          "lateral": sum(1 for x in v if -25 < x < 25)})(list(state["sesgo"].values())),
        furia=state["furia"], animo=state["animo"], aprendizaje=list(state["aprendizaje"])[:8],
        copy=(lambda c: {"activo": bool(state["config"]["copytrading"]), "mercados": len(c.subs),
                         "vistos": c.vistos, "traders": len(c.traders), "ranking": c.ranking(),
                         "feed": list(c.feed)[:20], "mood": c.mood()} if c else None)(state["copier"]),
        grafico=state["grafico"], ciclo=state["ciclo"], ahora=time.time(),
        curva=[r["ganancia"] for r in reversed(trades)],
        historico={"operaciones": tot["n"], "ganancia": round(tot["g"], 2), "ganadas": tot["w"] or 0},
        logs=list(logs)[-100:],
    )


if __name__ == "__main__":
    log(f"Motor del bot escuchando en http://{HOST}:{PORT} (solo local)")
    app.run(host=HOST, port=PORT, threaded=True)
