const $ = s => document.querySelector(s);
const api = async (action, data) => {
  const opt = data === undefined ? {} : {method: 'POST', body: JSON.stringify(data)};
  try { return await (await fetch(`api.php?action=${action}`, opt)).json(); }
  catch (e) { return {ok: false, motor: false, error: 'Sin respuesta del servidor'}; }
};
const money = v => v == null ? '—' : (v < 0 ? '-' : '') + '$' + Math.abs(v).toFixed(2);
const show = id => ['#view-login', '#view-dash', '#view-off'].forEach(v => $(v).classList.toggle('hidden', v !== id));
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let cfgLoaded = false, need2fa = false;

function fillConfig(cfg) {
  const f = $('#form-config');
  for (const [k, v] of Object.entries(cfg)) if (f[k]) f[k].value = Array.isArray(v) ? v.join(', ') : (k === 'min_payout' ? Math.round(v * 100) : v);
  cfgLoaded = true;
}

function render(s) {
  $('#d-email').textContent = s.email;
  $('#k-saldo').textContent = money(s.saldo);
  $('#k-estado').textContent = s.corriendo ? 'Operando' : 'Detenido';
  $('#k-estado').className = s.corriendo ? 'pos' : '';
  const g = s.sesion.ganancia;
  $('#k-sesion').textContent = (g > 0 ? '+' : '') + money(g);
  $('#k-sesion').className = g > 0 ? 'pos' : g < 0 ? 'neg' : '';
  $('#k-ops').textContent = `${s.sesion.operaciones} (${s.sesion.ganadas}/${s.sesion.perdidas})`;
  const h = s.historico;
  $('#k-acierto').textContent = h.operaciones ? (100 * h.ganadas / h.operaciones).toFixed(1) + '%' : '—';
  $('#btn-start').disabled = s.corriendo;
  $('#btn-stop').disabled = !s.corriendo;
  if (!cfgLoaded) fillConfig(s.config);
  const B = s.backtest || {};
  $('#k-mercados').textContent = B.probados ? `${(B.ganadores || []).length} / ${B.probados}` : '—';
  $('#bt-status').textContent = B.progreso ? `🧪 Backtest en curso: ${B.progreso.i}/${B.progreso.n} (${B.progreso.k})…`
    : B.probados ? `🧪 ${(B.ganadores || []).length} mercados ganadores de ${B.probados} probados. Solo opera en ellos.` : 'Backtest pendiente: se ejecuta al iniciar el bot.';
  $('#estr-list').innerHTML = (s.estrategias || []).map(e => `<tr><td>${esc(e.nombre)}</td><td>${e.n}</td>
    <td class="${e.w / e.n >= 0.55 ? 'pos' : e.w / e.n < 0.5 ? 'neg' : ''}">${Math.round(100 * e.w / e.n)}%</td>
    <td class="${e.g > 0 ? 'pos' : e.g < 0 ? 'neg' : ''}">${money(e.g)}</td><td>${e.susp ? '⏸ suspendida' : '✔ activa'}</td></tr>`).join('')
    || '<tr><td colspan="5" class="muted">Se llena con las próximas operaciones.</td></tr>';
  const R = s.radar;
  $('#radar-sum').innerHTML = R ? `<span class="pos">▲ ${R.sube} suben</span><span class="neg">▼ ${R.baja} bajan</span><span class="muted">◆ ${R.lateral} laterales</span>` : '';
  const VT = s.votos;
  $('#votos').innerHTML = VT ? `<span class="vt-h ${VT.sesgo >= 0 ? 'pos' : 'neg'}">${esc(VT.n)} · sesgo ${VT.sesgo > 0 ? '+' : ''}${VT.sesgo} · ${esc(VT.regimen)}</span>` +
    VT.votos.map(([n, v, d]) => `<span class="vt ${v > 0 ? 'up' : v < 0 ? 'dn' : ''}" title="${esc(d)}">${v > 0 ? '▲' : v < 0 ? '▼' : '◆'} ${esc(n)} <i>${esc(d)}</i></span>`).join('')
    : '<span class="muted">Analizando reglas…</span>';
  renderLab(s);
  const ES = s.estudio || {};
  $('#est-st').textContent = ES.corriendo ? `estudiando… ${ES.prog || ''}` : ES.datos ? `último estudio ${ES.datos.t} · ${ES.datos.mercados} mercados` : '';
  $('#est-list').innerHTML = ES.datos ? ES.datos.filas.slice().sort((a, b) => b.wr - a.wr).map(r =>
    `<tr><td>${r.tf / 60} min</td><td>${r.modo === 'cruce' ? 'flecha (cruce)' : 'surfear tendencia'}</td><td>${r.venc} vela(s)</td>
     <td class="${r.wr >= 0.55 ? 'pos' : r.wr < 0.5 ? 'neg' : ''}"><b>${(r.wr * 100).toFixed(1)}%</b></td><td>${r.n.toLocaleString()}</td></tr>`).join('')
    : '<tr><td colspan="5" class="muted">Pulsa "Estudiar mi script" (tarda 2-4 minutos).</td></tr>';
  const C = s.claros || [];
  const RG = s.regimenes;
  if (RG) $('#radar-sum').innerHTML += `<span class="muted">· ➡ ${RG.tendencia} en tendencia · 🔁 ${RG.rebote} de rebote · ~ ${RG.aleatorio} aleatorios</span>`;
  $('#claros-n').textContent = `· ${C.length} con dirección clara de ${(s.velocidad || {}).streams || 0} analizados juntos`;
  $('#claros').innerHTML = C.length ? C.map(([k, v]) => `<span class="cl ${v > 0 ? 'up' : 'dn'}">${v > 0 ? '▲' : '▼'} ${esc(k.replace('M:', '').replace('-OTC', ''))} <b>${Math.abs(v)}</b></span>`).join('')
    : '<span class="muted">Ninguno con dirección clara en esta vela.</span>';
  $('#modulos').innerHTML = (s.modulos || []).map(m => `<span class="mod ${m.ok ? 'on' : ''}"><i></i><b>${esc(m.n)}</b> ${esc(m.t)}</span>`).join('');
  const pk = s.sesion.pico || 0, cfgS = s.config;
  const gat = pk >= cfgS.proteger_desde ? (pk * (1 - cfgS.proteger_pct)).toFixed(2) : null;
  $('#k-seguro').textContent = (cfgS.proteger ? (gat ? `🛡 pico +${pk.toFixed(2)} · cobra si baja a +${gat}` : `🛡 seguro desde +${cfgS.proteger_desde}`) : '') +
    (s.asegurado ? ` · asegurado hoy +${s.asegurado.toFixed(2)}` : '');
  const P = B.pro;
  $('#pro-stats').innerHTML = P ? `📊 <b>Tu script PRO SIGNAL</b> en ${P.mercados} mercados: ${P.w + P.l} señales, acierto
    <b class="${P.wr >= 0.55 ? 'pos' : 'neg'}">${(P.wr * 100).toFixed(1)}%</b> ${P.wr >= 0.55 ? '(por encima del 55% necesario)' : '(por debajo del 55% necesario para ganar)'}`
    : 'Tu script PRO SIGNAL: se mide en el próximo backtest.';
  $('#bt-list').innerHTML = (B.ganadores || []).map(g => `<tr><td>${esc(g.k)}</td><td>${esc(g.estr_n || g.estr || '')}</td><td>${g.n}</td><td class="pos">${Math.round(g.wr * 100)}%</td><td>${g.ev > 0 ? '+' : ''}${(g.ev * 100).toFixed(1)}%</td><td class="muted">${g.p != null ? (g.p * 100).toFixed(2) + '%' : '—'}</td></tr>`).join('')
    || '<tr><td colspan="5" class="muted">Ningún mercado calificado todavía.</td></tr>';
  renderBoard(s);
  renderOps(s);
  if (typeof Swarm !== 'undefined') Swarm.update(s);
  if (typeof Hacker !== 'undefined') Hacker.update(s);
  renderMood(s);
  renderCopy(s);
  $('#abiertas').innerHTML = s.abiertas.length ? s.abiertas.map(a =>
    `<div><b>${a.direccion === 'call' ? '▲ CALL' : '▼ PUT'}</b> ${esc(a.activo)} · ${money(a.monto)} · ${esc(a.tipo)} · ${esc(a.hora)}</div>`).join('') : 'Ninguna.';

  const u = s.ultima_senal;
  $('#senal').innerHTML = u ? `<b>${esc(u.activo)}</b> · ${esc(u.hora)} · señal: <b>${u.senal ? esc(u.senal.toUpperCase()) : 'ninguna'}</b><br>
    <span class="muted">EMA rápida ${esc(u.ema_rapida)} · EMA lenta ${esc(u.ema_lenta)} · RSI ${esc(u.rsi)}</span>` : 'Sin datos aún.';

  const box = $('#logs'), atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 5;
  box.innerHTML = s.logs.map(l => `<div class="l-${l.level}">[${l.t}] ${esc(l.msg)}</div>`).join('');
  if (atBottom) box.scrollTop = box.scrollHeight;

  $('#trades').innerHTML = s.trades.map(t => `<tr><td>${esc(t.fecha)}</td><td>${esc(t.activo)}</td>
    <td>${t.direccion === 'call' ? '▲ CALL' : '▼ PUT'}</td><td>${money(t.monto)}</td><td>${t.expiracion}m</td>
    <td>${t.rsi ?? '—'}</td><td>${esc(t.resultado)}</td>
    <td class="${t.ganancia > 0 ? 'pos' : t.ganancia < 0 ? 'neg' : ''}">${money(t.ganancia)}</td>
    <td class="muted">${(t.origen || 'escaner').startsWith('copia') ? '👥 ' + esc(t.origen.slice(7)) : '🕷️ escáner'}</td></tr>`).join('')
    || '<tr><td colspan="9" class="muted">Aún no hay operaciones.</td></tr>';
}

async function tick() {
  const s = await api('status');
  const motorOn = s.ok;
  $('#engine').textContent = motorOn ? 'Motor: conectado' : 'Motor: desconectado';
  $('#engine').className = 'engine ' + (motorOn ? 'on' : 'off');
  if (!motorOn) return show('#view-off');
  if (!s.libreria) { show('#view-login'); $('#login-msg').textContent = 'Falta la librería iqoptionapi. Ejecuta instalar.bat'; $('#login-msg').className = 'msg err'; return; }
  if (!s.conectado) return show('#view-login');
  show('#view-dash');
  render(s);
}

$('#form-login').addEventListener('submit', async e => {
  e.preventDefault();
  const f = e.target, msg = $('#login-msg'), btn = f.querySelector('button');
  btn.disabled = true; msg.className = 'msg'; msg.textContent = 'Conectando con IQ Option…';
  const r = need2fa ? await api('login2fa', {codigo: f.codigo.value})
                    : await api('login', {email: f.email.value, password: f.password.value});
  btn.disabled = false;
  if (r.requiere_2fa) { need2fa = true; $('#box-2fa').classList.remove('hidden'); }
  if (r.ok) { f.password.value = ''; need2fa = false; msg.textContent = ''; tick(); }
  else { msg.className = 'msg err'; msg.textContent = r.error; }
});

$('#form-config').addEventListener('submit', async e => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target));
  const r = await api('config', data);
  $('#cfg-msg').className = 'msg ' + (r.ok ? 'ok' : 'err');
  $('#cfg-msg').textContent = r.ok ? 'Guardado.' : r.error;
  if (r.ok) fillConfig(r.config);
});

$('#btn-start').onclick = async () => { const r = await api('start', {}); if (!r.ok) alert(r.error); tick(); };
$('#btn-stop').onclick = async () => { await api('stop', {}); tick(); };
$('#btn-logout').onclick = async () => { if (confirm('¿Cerrar sesión y detener el bot?')) { await api('logout', {}); cfgLoaded = false; tick(); } };

tick();
setInterval(tick, 1000);

/* ---------- tablero de mercados + araña ---------- */
const tiles = new Map();          // key -> elemento
let lastTradeId = null, spiderKey = null, spiderBusy = false;
const ESTADO_TXT = {reserva: 'en reserva', activo: 'vigilando', operando: 'operando', bloqueado: 'no disponible', bajo_payout: 'payout bajo', cerrado: 'cerrado'};

function renderBoard(s) {
  const board = $('#board'), hide = !$('#hide-closed').checked;
  const enJuego = m => m.e === 'activo' || m.e === 'operando';
  const mapa = s.mapa || [];
  const cats = {};
  for (const m of mapa) (cats[m.cat] ||= []).push(m);
  const abiertos = mapa.filter(m => m.e !== 'cerrado').length;
  $('#board-count').textContent = `· ${mapa.filter(enJuego).length} en juego · ${abiertos} abiertos`;

  // grupos por categoría (se crean una vez y se reutilizan)
  for (const [cat, list] of Object.entries(cats)) {
    let g = board.querySelector(`.cat[data-cat="${CSS.escape(cat)}"]`);
    if (!g) {
      g = document.createElement('div'); g.className = 'cat'; g.dataset.cat = cat;
      g.innerHTML = `<h3></h3><div class="tiles"></div>`;
      board.appendChild(g);
    }
    const vis = list.filter(m => !hide || enJuego(m));
    g.querySelector('h3').textContent = `${cat} · ${list.filter(m => m.e !== 'cerrado').length}/${list.length}`;
    g.classList.toggle('hidden', vis.length === 0);
    const wrap = g.querySelector('.tiles');
    list.forEach(m => {
      let t = tiles.get(m.k);
      if (!t) {
        // el cuadro se construye UNA vez; luego solo se actualizan sus textos (sin parpadeos)
        t = document.createElement('div');
        t.innerHTML = `<span class="tag-m"></span><b></b><div class="live-p"></div><div class="bt"></div>
          <div class="meta"><span class="py"></span><span class="pl"></span></div><div class="sgbar"><i></i></div>`;
        t._el = {tag: t.children[0], name: t.children[1], live: t.children[2], bt: t.children[3],
                 py: t.querySelector('.py'), pl: t.querySelector('.pl'), sg: t.querySelector('.sgbar i')};
        t._el.name.textContent = m.n;
        tiles.set(m.k, t);
      }
      if (t.parentNode !== wrap) wrap.appendChild(t);
      const cls = `tile ${m.e}` + (m.k === s.escaneando ? ' scan' : '') + (hide && !enJuego(m) ? ' hidden' : '');
      if (t._cls !== cls) {
        const flash = [...t.classList].filter(c => c.startsWith('flash'));
        t.className = cls + (flash.length ? ' ' + flash.join(' ') : ''); t._cls = cls;
      }
      const E = t._el, set = (el, v) => { if (el._v !== v) { el.textContent = v; el._v = v; } };
      const trend = m.s === 'alcista' ? '▲' : m.s === 'bajista' ? '▼' : '·';
      const pv = (s.precios || {})[m.k], prevP = t._p;
      t._p = pv ? pv[0] : null;
      set(E.tag, m.m === 'margen' ? 'MARGEN' : '');
      set(E.live, pv ? (Math.abs(pv[0]) >= 100 ? pv[0].toFixed(2) : pv[0].toFixed(5)) : '');
      const dir = pv && prevP != null ? (pv[0] > prevP ? 'live-p up' : pv[0] < prevP ? 'live-p dn' : E.live.className) : 'live-p';
      if (E.live.className !== dir) E.live.className = dir;
      set(E.bt, m.bt ? `BT ${m.bt[0]}% · ${m.bt[1]} señ.` : '');
      const btc = 'bt' + (m.bt && m.bt[0] >= 58 ? ' good' : '');
      if (E.bt.className !== btc) E.bt.className = btc;
      const sg = m.sg;
      set(E.py, `${m.p ? m.p + '%' : (m.m === 'margen' ? 'x' + s.config.apalancamiento : '—')} ${sg == null ? trend : (sg >= 25 ? '▲' : sg <= -25 ? '▼' : '◆') + ' ' + Math.abs(sg)}`);
      const sgw = sg == null ? '0%' : Math.min(100, Math.abs(sg)) + '%', sgc = sg == null ? '' : sg >= 0 ? 'up' : 'dn';
      if (E.sg.style.width !== sgw) E.sg.style.width = sgw;
      if (E.sg.className !== sgc) E.sg.className = sgc;
      set(E.pl, m.o ? (m.g > 0 ? '+' : '') + m.g.toFixed(2) : '');
      const plc = 'pl ' + (m.g > 0 ? 'pos' : m.g < 0 ? 'neg' : '');
      if (E.pl.className !== plc) E.pl.className = plc;
      const title = `${m.n} · ${m.cat} · ${ESTADO_TXT[m.e]}${m.p ? ' · payout ' + m.p + '%' : ''} · ${m.o} operaciones`;
      if (t.title !== title) t.title = title;
    });
  }
  moveSpider(s);
  detectNewResults(s);
}

function tilePos(el) {
  const wrap = $('#board-wrap'), r = el.getBoundingClientRect(), w = wrap.getBoundingClientRect();
  return {x: r.left - w.left + wrap.scrollLeft + r.width / 2 - 23, y: r.top - w.top + wrap.scrollTop - 18};
}

function moveSpider(s, forceKey) {
  if (spiderBusy && !forceKey) return;
  const sp = $('#spider');
  const operando = (s.abiertas || [])[0];
  const key = forceKey || s.escaneando || (operando && operando.key) || spiderKey;
  const st = $('#spider-status') || {set textContent(v) {}};
  if (!s.corriendo) st.textContent = 'La araña descansa. Pulsa “Iniciar bot” para que salga a cazar.';
  else if (s.escaneando) st.textContent = `🕷️ La araña revisa ${s.escaneando.replace('M:', '')} buscando señal…`;
  else if (operando) st.textContent = `🕷️ La araña vigila ${s.abiertas.length} operación(es) abierta(s)…`;
  else st.textContent = '🕷️ La araña espera el cierre de la próxima vela…';
  const el = key && tiles.get(key);
  if (!el || el.classList.contains('hidden')) return;
  const p = tilePos(el);
  const moved = Math.abs(parseFloat(sp.style.left || 0) - p.x) + Math.abs(parseFloat(sp.style.top || 0) - p.y) > 4;
  sp.style.left = p.x + 'px'; sp.style.top = p.y + 'px';
  if (moved) { sp.classList.add('walking'); clearTimeout(sp._w); sp._w = setTimeout(() => sp.classList.remove('walking'), 1150); }
  spiderKey = key;
}

function detectNewResults(s) {
  const t = s.trades || [];
  if (!t.length) return;
  if (lastTradeId === null) { lastTradeId = t[0].id; return; }
  const nuevos = t.filter(x => x.id > lastTradeId).reverse();
  lastTradeId = t[0].id;
  nuevos.forEach((tr, i) => setTimeout(() => celebrate(s, tr), i * 1800));
}

function keyFor(s, tr) {
  const name = tr.activo.replace(/ \(margen.*\)$/, '');
  return tr.activo.includes('(margen') ? 'M:' + name : name;
}

function celebrate(s, tr) {
  const key = keyFor(s, tr), el = tiles.get(key);
  if (!el) { if (tr.ganancia < 0) rage(s, key, tr); return; }
  const win = tr.ganancia > 0;
  el.classList.add(win ? 'flash-win' : 'flash-loss');
  setTimeout(() => el.classList.remove('flash-win', 'flash-loss'), 1300);
  if (typeof Swarm !== 'undefined' && Swarm.on) { Swarm.result(tr, el); if (!win) rage(s, key, tr); return; }
  if (!win) { rage(s, key, tr); return; }
  happy();
  // la araña camina al mercado y jala la ganancia hasta el KPI
  spiderBusy = true;
  moveSpider(s, key);
  setTimeout(() => {
    const sp = $('#spider'); sp.classList.add('pulling');
    const from = el.getBoundingClientRect(), to = $('#k-sesion').getBoundingClientRect();
    const c = document.createElement('div'); c.className = 'coin';
    c.textContent = '+$' + tr.ganancia.toFixed(2);
    c.style.left = from.left + from.width / 2 - 25 + 'px'; c.style.top = from.top + 'px';
    document.body.appendChild(c);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      c.style.left = to.left + to.width / 2 - 25 + 'px'; c.style.top = to.top + 10 + 'px'; c.style.transform = 'scale(1.3)';
    }));
    setTimeout(() => {
      c.style.opacity = 0; sp.classList.remove('pulling');
      const k = $('#k-sesion').closest('.kpi'); k.classList.add('bump'); setTimeout(() => k.classList.remove('bump'), 700);
      setTimeout(() => c.remove(), 400); spiderBusy = false;
    }, 1400);
  }, 1200);
}

$('#hide-closed').addEventListener('change', () => tick());
