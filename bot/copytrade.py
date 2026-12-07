"""Copytrading en tiempo real con datos de IQ Option.

1. Se suscribe al flujo en vivo de operaciones de otros traders ("live deals").
2. Registra cada operacion observada (trader, activo, direccion, vencimiento).
3. Cuando vence, mira el precio real y califica al trader (gano / perdio).
4. Solo copia a traders con historial observado suficiente y buen % de acierto.
"""
import time
from collections import deque

import iqoptionapi.constants as OP_code

LIVE = "live-deal-binary-option-placed"


def _g(m, *keys, default=None):
    for k in keys:
        if k in m and m[k] is not None:
            return m[k]
    return default


class CopyTrader:
    def __init__(self, broker, lock, log):
        self.br, self.lock, self.log = broker, lock, log
        self.subs = []            # activos suscritos
        self.deals = {}           # option_id -> deal
        self.traders = {}         # user_id -> stats
        self.feed = deque(maxlen=40)
        self.copiados = set()
        self.ultima_eval = 0
        self.vistos = 0
        self.raw_logged = False

    @property
    def raw(self):
        return self.br.raw

    # ---------------------------------------------------------- suscripciones
    def subscribe(self, nombres):
        nuevos = [n for n in nombres if n not in self.subs and n in OP_code.ACTIVES]
        for n in nuevos:
            aid = OP_code.ACTIVES[n]
            try:
                with self.lock:
                    self.raw.Subscribe_Live_Deal(LIVE, aid, "turbo")
                    self.raw.Subscribe_Live_Deal(LIVE, aid, "binary")
                    self.raw.Subscribe_Live_Deal("live-deal", aid, "turbo-option")
                    self.raw.subscribe_Traders_mood(aid)
                self.subs.append(n)
            except Exception as e:
                self.log(f"No se pudo suscribir a {n}: {e}", "warn")
        if nuevos:
            self.log(f"Copytrading: escuchando operaciones en vivo de {len(self.subs)} mercados.")

    def mood(self):
        out = {}
        tm = getattr(self.raw, "traders_mood", {}) or {}
        for n in self.subs:
            v = tm.get(OP_code.ACTIVES.get(n))
            if v is not None:
                out[n] = round(float(v) * 100)   # % de traders que compran (CALL)
        return out

    # ---------------------------------------------------------- ciclo
    def tick(self):
        """Lee operaciones nuevas, califica las vencidas. Devuelve operaciones copiables."""
        nuevas = self._drain()
        if time.time() - self.ultima_eval > 8:
            self._evaluar()
            self.ultima_eval = time.time()
        return nuevas

    def _drain(self):
        now = time.time()
        nuevas = []
        store = self.raw.live_deal_data
        id2name = {}
        for k, v in OP_code.ACTIVES.items():
            id2name.setdefault(v, k)
        for k, v in self.br.assets.items():
            id2name[v["id"]] = k
        dq = self.br.live_deals
        if True:
            while dq:
                try:
                    m = dq.pop()
                except IndexError:
                    break
                if not self.raw_logged:
                    self.log("Copytrading: primer dato en vivo recibido (" + ", ".join(sorted(m.keys())[:12]) + ")")
                    self.raw_logged = True
                n = id2name.get(_g(m, "active_id", "instrument_active_id"), "?")
                oid = _g(m, "option_id", "id")
                uid = _g(m, "user_id")
                d = str(_g(m, "direction", "instrument_dir", "side", default="")).lower()
                d = {"buy": "call", "sell": "put"}.get(d, d)
                if oid is None or uid is None or d not in ("call", "put"):
                    continue
                created = float(_g(m, "created_at", "open_time_millisecond", default=now * 1000))
                created = created / 1000 if created > 1e11 else created
                exp = float(_g(m, "expiration", "expiration_time", default=created + 60))
                exp = exp / 1000 if exp > 1e11 else exp
                deal = {"oid": oid, "uid": uid, "nombre": _g(m, "name", "user_name", default=f"Trader {uid}"),
                        "pais": _g(m, "flag", "country", default=""), "activo": n, "dir": d,
                        "monto": float(_g(m, "amount_enrolled", "amount", default=0) or 0),
                        "creado": created, "vence": exp, "res": None}
                self.vistos += 1
                self.deals[oid] = deal
                t = self.traders.setdefault(uid, {"uid": uid, "nombre": deal["nombre"], "pais": deal["pais"],
                                                  "n": 0, "w": 0, "vol": 0.0, "ult": 0})
                t["vol"] += deal["monto"]
                t["ult"] = now
                ballena = deal["monto"] >= 500
                self.feed.appendleft({"t": time.strftime("%H:%M:%S"), "tipo": "ballena" if ballena else "deal",
                                      "nombre": deal["nombre"], "pais": deal["pais"], "activo": n, "dir": d,
                                      "monto": round(deal["monto"], 2)})
                if now - created < 10 and exp - now > 40:
                    nuevas.append(deal)
        # limpiar memoria
        if len(self.deals) > 5000:
            for k in sorted(self.deals, key=lambda k: self.deals[k]["creado"])[:2000]:
                self.deals.pop(k, None)
        return nuevas

    def _evaluar(self):
        now = time.time()
        pendientes = [d for d in self.deals.values() if d["res"] is None and d["vence"] < now - 3]
        por_activo = {}
        for d in pendientes:
            por_activo.setdefault(d["activo"], []).append(d)
        for activo, lista in por_activo.items():
            desde = min(d["creado"] for d in lista)
            if now - desde > 900:   # demasiado viejas: descartar
                for d in lista:
                    if now - d["creado"] > 900:
                        d["res"] = "?"
                lista = [d for d in lista if d["res"] is None]
                if not lista:
                    continue
                desde = min(d["creado"] for d in lista)
            count = min(200, int((now - desde) / 5) + 3)
            with self.lock:
                velas = self.br.candles(activo, 5, count, timeout=5)
            if not velas:
                continue

            def precio(ts):
                for v in velas:
                    if v["from"] <= ts < v["from"] + 5:
                        return v["close"]
                return None
            for d in lista:
                e, s = precio(d["creado"]), precio(d["vence"] - 1)
                if e is None or s is None:
                    continue
                gano = (s > e) if d["dir"] == "call" else (s < e)
                d["res"] = "w" if gano else ("e" if s == e else "l")
                t = self.traders.get(d["uid"])
                if t and d["res"] != "e":
                    t["n"] += 1
                    t["w"] += 1 if gano else 0

    # ---------------------------------------------------------- ranking
    def es_copiable(self, uid, min_ops, min_wr):
        t = self.traders.get(uid)
        return bool(t and t["n"] >= min_ops and t["w"] / t["n"] >= min_wr)

    def ranking(self, top=12):
        lst = [t for t in self.traders.values() if t["n"] > 0]
        lst.sort(key=lambda t: (-(t["w"] + 1) / (t["n"] + 2), -t["n"]))   # acierto suavizado
        return [{"nombre": t["nombre"], "pais": t["pais"], "n": t["n"], "w": t["w"],
                 "wr": round(100 * t["w"] / t["n"]), "vol": round(t["vol"], 2)} for t in lst[:top]]
