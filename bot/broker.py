"""Capa robusta sobre iqoptionapi.

La libreria original espera respuestas en bucles infinitos ("while x == None: pass")
y usa IDs de activos desactualizados. Aqui se reimplementan las llamadas criticas
con tiempo limite y se carga la lista real de activos desde el servidor.
"""
import json
import time
from collections import Counter, deque
from datetime import datetime, timedelta

import iqoptionapi.constants as OP_code
import iqoptionapi.global_value as global_value
from iqoptionapi.expiration import get_expiration_time


def wait_for(pred, timeout, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = pred()
            if v is not None and v is not False:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


class Broker:
    def __init__(self, iq):
        self.iq = iq          # IQ_Option (stable_api)
        self.assets = {}      # nombre -> {id, payout, tipo, abierto, cat}
        self.margin = {}      # nombre -> {tipo, active_id, abierto, cat}
        self.ws_names = Counter()          # diagnostico: mensajes recibidos por nombre
        self.live_deals = deque(maxlen=3000)  # operaciones en vivo de otros traders
        self.live_samples = deque(maxlen=5)
        self.stream = {}       # (active_id, size) -> {from: vela}
        self.stream_t = {}     # (active_id, size) -> ultima actualizacion
        self.ticks = 0         # actualizaciones de precio recibidas
        self.install_tap()

    def install_tap(self):
        """Intercepta los mensajes del websocket (sin depender de los handlers de la libreria)."""
        try:
            wss = self.iq.api.websocket_client.wss
        except Exception:
            return
        orig = getattr(wss, "_orig_on_message", None) or wss.on_message
        wss._orig_on_message = orig
        broker = self

        def tap(app, message):
            try:
                m = json.loads(str(message))
                name = m.get("name", "?")
                broker.ws_names[name] += 1
                if name == "candle-generated":
                    c = m["msg"]
                    k = (int(c["active_id"]), int(c["size"]))
                    book = broker.stream.get(k)
                    if book is not None:
                        book[int(c["from"])] = c
                        if len(book) > 160:
                            for f in sorted(book)[:len(book) - 150]:
                                book.pop(f, None)
                        broker.stream_t[k] = time.time()
                        broker.ticks += 1
                if "deal" in name or "mood" in name or "leaderboard" in name:
                    if len(broker.live_samples) < 5:
                        broker.live_samples.append(str(message)[:400])
                    if name.startswith("live-deal"):
                        broker.live_deals.appendleft(m.get("msg") or {})
            except Exception:
                pass
            try:
                orig(message)
            except Exception:
                pass
        wss.on_message = tap

    @property
    def raw(self):
        return self.iq.api

    # ------------------------------------------------------------ cuenta
    def ensure_practice(self):
        if self.iq.get_balance_mode() != "PRACTICE":
            self.iq.change_balance("PRACTICE")
        if self.iq.get_balance_mode() != "PRACTICE":
            raise RuntimeError("La cuenta activa no es DEMO. Operacion bloqueada.")

    def balance(self, timeout=8):
        self.raw.balances_raw = None
        self.raw.get_balances()
        data = wait_for(lambda: self.raw.balances_raw, timeout)
        if not data:
            return None
        for b in data["msg"]:
            if b["id"] == global_value.balance_id:
                return b["amount"]
        return None

    # ------------------------------------------------------------ activos
    def refresh_assets(self, timeout=30):
        """Carga activos binarios/turbo abiertos con su payout real."""
        self.raw.api_option_init_all_result_v2 = None
        self.raw.get_api_option_init_all_v2()
        data = wait_for(lambda: self.raw.api_option_init_all_result_v2, timeout, 0.1)
        if not data:
            raise RuntimeError("IQ Option no envio la lista de activos (timeout)")
        found = {}
        for tipo in ("turbo", "binary"):
            for aid, a in (data.get(tipo, {}).get("actives", {}) or {}).items():
                name = str(a.get("name", "")).split(".")[-1]
                if not name:
                    continue
                OP_code.ACTIVES[name] = int(aid)
                abierto = bool(a.get("enabled")) and not a.get("is_suspended")
                try:
                    payout = (100 - a["option"]["profit"]["commission"]) / 100
                except Exception:
                    payout = None
                prev = found.get(name)
                if prev is None or (abierto and not prev["abierto"]) or                         (abierto == prev["abierto"] and tipo == "turbo"):
                    found[name] = {"id": int(aid), "payout": payout, "tipo": tipo,
                                   "abierto": abierto, "cat": categoria(name)}
        self.assets = found
        return found

    def refresh_margin(self, timeout=10):
        """Instrumentos con margen (forex / cripto / acciones-CFD)."""
        found = {}
        for tipo in ("forex", "crypto", "cfd"):
            self.raw.instruments = None
            try:
                self.raw.get_instruments(tipo)
            except Exception:
                continue
            data = wait_for(lambda: self.raw.instruments, timeout, 0.1)
            if not data:
                continue
            now = time.time()
            for ins in data.get("instruments", []):
                name = ins.get("id") or ins.get("name")
                if not name:
                    continue
                if ins.get("active_id") is not None:
                    OP_code.ACTIVES.setdefault(name, int(ins["active_id"]))
                abierto = any(sc["open"] < now < sc["close"] for sc in ins.get("schedule", []))
                found[name] = {"tipo": tipo, "active_id": ins.get("active_id"), "abierto": abierto,
                               "cat": {"forex": "Forex margen", "crypto": "Cripto margen",
                                       "cfd": "Acciones/CFD"}[tipo]}
        if found or not self.margin:
            self.margin = found
        return self.margin

    # ------------------------------------------------------------ velas
    def candles(self, name, tf, count, timeout=10):
        if name not in OP_code.ACTIVES:
            return None
        self.raw.candles.candles_data = None
        self.raw.getcandles(OP_code.ACTIVES[name], tf, count, time.time())
        r = wait_for(lambda: self.raw.candles.candles_data, timeout)
        if r is None:
            # una respuesta atrasada no debe confundirse con la del siguiente mercado
            time.sleep(0.6)
            self.raw.candles.candles_data = None
        return r

    # ------------------------------------------------------------ streaming
    def stream_on(self, name, tf):
        """Carga historial una vez y se suscribe a las velas en tiempo real."""
        aid = OP_code.ACTIVES.get(name)
        if aid is None:
            return False
        k = (int(aid), int(tf))
        if k in self.stream:
            self.raw.subscribe(aid, tf)   # re-suscribir no hace dano
            return True
        hist = self.candles(name, tf, 130, timeout=2.5)
        if not hist:
            return False
        self.stream[k] = {int(c["from"]): c for c in hist}
        self.stream_t[k] = time.time()
        self.raw.subscribe(aid, tf)
        return True

    def stream_candles(self, name, tf, max_age=15):
        """Velas en memoria (sin red). None si el stream esta parado."""
        aid = OP_code.ACTIVES.get(name)
        k = (int(aid), int(tf)) if aid is not None else None
        book = self.stream.get(k)
        if not book or time.time() - self.stream_t.get(k, 0) > max_age:
            return None
        return [book[f] for f in sorted(book)]

    # ------------------------------------------------------------ compras
    def buy_binary(self, amount, name, direction, minutes, timeout=8):
        req = f"b{int(time.time()*1000)}"
        self.raw.buy_multi_option = {}
        self.raw.result = None
        self.raw.buyv3(amount, OP_code.ACTIVES[name], direction, minutes, req)

        def done():
            r = self.raw.buy_multi_option.get(req)
            if r is None:
                return None
            return r
        r = wait_for(done, timeout)
        if r is None:
            return False, "sin respuesta del servidor"
        if "message" in r:
            return False, r["message"]
        if r.get("id"):
            return True, int(r["id"])
        return False, str(r)

    def buy_binary_lote(self, ordenes, timeout=2.5):
        """Envia TODAS las ordenes de golpe y luego espera las respuestas (no una por una).
        ordenes: [(monto, activo, direccion, minutos)]  ->  [(ok, id_o_mensaje)]"""
        self.raw.buy_multi_option = {}
        base = int(time.time() * 1000)
        reqs = []
        for i, (amount, name, direction, minutes) in enumerate(ordenes):
            req = f"L{base}_{i}"
            try:
                self.raw.buyv3(amount, OP_code.ACTIVES[name], direction, minutes, req)
                reqs.append(req)
            except Exception:
                reqs.append(None)
        fin = time.time() + timeout
        while time.time() < fin:
            if all(r is None or r in self.raw.buy_multi_option for r in reqs):
                break
            time.sleep(0.02)
        out = []
        for r in reqs:
            m = self.raw.buy_multi_option.get(r) if r else None
            if m is None:
                out.append((False, "sin respuesta del servidor"))
            elif "message" in m:
                out.append((False, m["message"]))
            elif m.get("id"):
                out.append((True, int(m["id"])))
            else:
                out.append((False, str(m)[:120]))
        return out

    def buy_digital(self, amount, name, direction, minutes, timeout=8):
        if minutes not in (1, 5, 15):
            return False, "digital solo admite 1, 5 o 15 min"
        action = "C" if direction == "call" else "P"
        ts = int(self.raw.timesync.server_timestamp)
        if minutes == 1:
            exp, _ = get_expiration_time(ts, 1)
        else:
            d = datetime.fromtimestamp(ts) + timedelta(minutes=1, seconds=30)
            while not (d.minute % minutes == 0 and time.mktime(d.timetuple()) - ts > 30):
                d += timedelta(minutes=1)
            exp = time.mktime(d.timetuple())
        inst = f"do{name}{datetime.utcfromtimestamp(exp).strftime('%Y%m%d%H%M')}PT{minutes}M{action}SPT"
        self.raw.digital_option_placed_id = None
        self.raw.place_digital_option(inst, amount)
        r = wait_for(lambda: self.raw.digital_option_placed_id, timeout)
        if r is None:
            return False, "sin respuesta del servidor"
        if isinstance(r, int):
            return True, r
        return False, str(r)

    def buy_margin(self, tipo, name, direction, amount, leverage, sl_pct, tp_pct, timeout=10):
        side = "buy" if direction == "call" else "sell"
        self.raw.buy_order_id = None
        self.raw.buy_order(
            instrument_type=tipo, instrument_id=name, side=side, amount=amount,
            leverage=leverage, type="market", limit_price=None, stop_price=None,
            stop_lose_kind="percent", stop_lose_value=float(sl_pct),
            take_profit_kind="percent", take_profit_value=float(tp_pct),
            use_trail_stop=False, auto_margin_call=False, use_token_for_commission=False)
        oid = wait_for(lambda: self.raw.buy_order_id, timeout)
        if oid is None:
            return False, "sin respuesta del servidor"
        for _ in range(5):
            self.raw.order_data = None
            self.raw.get_order(oid)
            od = wait_for(lambda: self.raw.order_data, 5)
            if not od:
                break
            if od.get("status") != 2000:
                return False, str(od.get("msg"))
            st = od["msg"].get("status")
            if st == "rejected":
                return False, od["msg"].get("reject_status", "rechazada")
            if st != "pending_new":
                return True, int(oid)
            time.sleep(1)
        return True, int(oid)

    def sell_binary(self, option_id, timeout=6):
        """Vende (cierra) una binaria antes de vencer."""
        self.raw.sold_options_respond = None
        self.raw.sell_option([int(option_id)])
        r = wait_for(lambda: self.raw.sold_options_respond, timeout)
        if r is None:
            return False, "sin respuesta"
        msg = r.get("msg")
        if isinstance(msg, dict):
            info = msg.get(str(option_id)) or msg.get(int(option_id))
            if isinstance(info, dict) and info.get("buyback_state") == "sold":
                return True, round(float(info.get("profit_amount", 0)) - float(info.get("sum", 0)), 2)
            if msg.get("message"):
                return False, msg["message"]
        return False, str(msg)[:200]

    def sell_binary_lote(self, ids, timeout=3):
        """Cierra VARIAS binarias con una sola orden. Devuelve {id: (ok, ganancia_neta)}."""
        self.raw.sold_options_respond = None
        self.raw.sell_option([int(i) for i in ids])
        r = wait_for(lambda: self.raw.sold_options_respond, timeout)
        out = {i: (False, None) for i in ids}
        msg = (r or {}).get("msg")
        if isinstance(msg, dict):
            for i in ids:
                info = msg.get(str(i)) or msg.get(int(i))
                if isinstance(info, dict) and info.get("buyback_state") == "sold":
                    out[i] = (True, round(float(info.get("profit_amount", 0)) - float(info.get("sum", 0)), 2))
        return out

    def margin_position_id(self, order_id):
        p = ((self.raw.order_async.get(order_id) or {}).get("position-changed") or {}).get("msg") or {}
        return p.get("id")

    def close_margin(self, position_id):
        self.raw.close_position(position_id)

    # ------------------------------------------------------------ resultados
    def result_binary(self, order_id):
        """Ganancia neta o None si aun no cierra."""
        o = self.raw.order_async.get(order_id) or {}
        m = (o.get("option-closed") or {}).get("msg")
        if m:
            return float(m.get("profit_amount", 0)) - float(m.get("amount", 0))
        p = (o.get("position-changed") or {}).get("msg")
        if p and p.get("status") == "closed":
            return _pnl(p)
        return None

    def result_margin(self, order_id):
        return self.result_digital(order_id)

    def result_digital(self, order_id):
        o = self.raw.order_async.get(order_id) or {}
        p = (o.get("position-changed") or {}).get("msg")
        if p and p.get("status") == "closed":
            return _pnl(p)
        return None


def _pnl(p):
    if p.get("pnl_realized") is not None and p.get("close_reason") != "expired":
        return float(p["pnl_realized"])
    if p.get("close_profit") is not None and p.get("invest") is not None:
        return float(p["close_profit"]) - float(p["invest"])
    return float(p.get("pnl_realized") or 0)


CRYPTO = {"BTC", "ETH", "LTC", "XRP", "BCH", "EOS", "ADA", "SOL", "DOGE", "DOT", "TRX", "BNB",
          "SEI", "SHIB", "MATIC", "AVAX", "LINK", "TON", "NEAR", "ATOM", "XLM", "PEPE", "SUI",
          "ARB", "APT", "OP", "INJ", "TIA", "WIF", "BONK", "FLOKI", "ORDI", "STX", "IOTA", "XMR"}
FIAT = {"EUR", "USD", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "MXN", "BRL", "SGD", "HKD",
        "NOK", "SEK", "TRY", "ZAR", "PLN", "CNH", "INR", "THB", "IDR", "KES", "NGN"}
COMMOD = {"XAU", "XAG", "GOLD", "SILVER", "OIL", "BRENT", "WTI", "XNG", "NATGAS", "UKOUSD", "USOUSD"}


def categoria(name):
    base = name.upper().replace("-OTC", "").replace("-OP", "").replace("/", "")
    otc = "-OTC" in name.upper()
    if any(base.startswith(c) for c in COMMOD):
        cat = "Materias primas"
    elif any(base.startswith(c) and base[len(c):] in ("USD", "USDT", "EUR", "") for c in CRYPTO):
        cat = "Cripto"
    elif len(base) == 6 and base[:3] in FIAT and base[3:] in FIAT:
        cat = "Forex"
    elif any(k in base for k in ("SPX", "NDX", "DJI", "DAX", "FTSE", "NIK", "US30", "US500", "USNDAQ",
                                    "GER30", "UK100", "JP225", "EXY", "AUS200", "FR40", "HK50", "IDX")):
        cat = "Indices"
    else:
        cat = "Acciones"
    return cat + (" OTC" if otc else "")
