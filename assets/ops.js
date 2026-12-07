/* ---------- centro de operaciones: escáner, agentes, feed, curva ---------- */
const SPIDER_SVG = () => $('#spider svg').outerHTML;
let lastScan = null, feedTop = null, clockOffset = 0;
const agentSpiders = new Map();

function fmtP(v) { return v == null ? '—' : (Math.abs(v) >= 100 ? v.toFixed(2) : v.toFixed(5)); }

function setupCanvas(cv) {
  const dpr = window.devicePixelRatio || 1, w = cv.clientWidth;
  if (!cv._h) cv._h = cv.height;
  if (cv._w !== w || cv._dpr !== dpr) {
    cv.width = w * dpr; cv.height = cv._h * dpr; cv.style.height = cv._h + 'px'; cv._w = w; cv._dpr = dpr;
  }
  const ctx = cv.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return {ctx, w, h: cv._h};
}

function drawChart(g) {
  const cv = $('#chart'); const {ctx, w, h} = setupCanvas(cv);
  ctx.clearRect(0, 0, w, h);
  const V = g && g.v && g.v.length > 2 ? g.v : null;
  if (!V) { ctx.fillStyle = '#6e7681'; ctx.font = '12px system-ui'; ctx.fillText('Esperando datos del escáner…', 12, h / 2); return; }
  const AX = 62, n = V.length, cw = (w - AX - 8) / n;
  const S = window._lastStatus || {}, ab = (S.abiertas || []).find(a => a.key === g.k);
  const series = [g.f, g.s, g.t].filter(x => x && x.length).flat();
  let mn = Math.min(...V.map(c => c[2]), ...series), mx = Math.max(...V.map(c => c[1]), ...series);
  if (ab && ab.entrada) { mn = Math.min(mn, ab.entrada); mx = Math.max(mx, ab.entrada); }
  const pad = (mx - mn) * 0.08 || 1e-6; mn -= pad; mx += pad;
  const Y = v => 6 + (mx - v) * (h - 12) / (mx - mn), X = i => 4 + i * cw + cw / 2;
  // rejilla + eje de precios
  ctx.font = '10px Consolas, monospace'; ctx.textAlign = 'left';
  for (let k = 0; k <= 4; k++) {
    const v = mn + (mx - mn) * k / 4, y = Y(v);
    ctx.strokeStyle = '#1b222c'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w - AX, y); ctx.stroke();
    ctx.fillStyle = '#6e7681'; ctx.fillText(fmtP(v), w - AX + 6, y + 3);
  }
  // velas
  V.forEach((c, i) => {
    const [o, hi, lo, cl] = c, up = cl >= o, x = X(i);
    ctx.strokeStyle = ctx.fillStyle = up ? '#26a69a' : '#ef5350';
    ctx.beginPath(); ctx.moveTo(x, Y(hi)); ctx.lineTo(x, Y(lo)); ctx.stroke();
    const y1 = Y(Math.max(o, cl)), y2 = Y(Math.min(o, cl));
    ctx.fillRect(x - Math.max(1, cw * 0.32), y1, Math.max(2, cw * 0.64), Math.max(1, y2 - y1));
  });
  // medias móviles (alineadas a la derecha; la última vela está en formación)
  const line = (arr, color) => {
    if (!arr || arr.length < 2) return;
    const off = (n - 1) - arr.length; ctx.strokeStyle = color; ctx.lineWidth = 1.4; ctx.beginPath();
    arr.forEach((v, i) => i ? ctx.lineTo(X(i + off), Y(v)) : ctx.moveTo(X(i + off), Y(v))); ctx.stroke();
  };
  line(g.t, '#a371f7aa'); line(g.s, '#d29922'); line(g.f, '#2f81f7');
  // línea de entrada de la operación abierta en este mercado
  if (ab && ab.entrada) {
    const y = Y(ab.entrada), col = ab.direccion === 'call' ? '#26a69a' : '#ef5350';
    ctx.setLineDash([5, 4]); ctx.strokeStyle = col; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w - AX, y); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = col; ctx.fillRect(w - AX, y - 8, AX, 16); ctx.fillStyle = '#fff';
    ctx.fillText((ab.direccion === 'call' ? '▲ ' : '▼ ') + fmtP(ab.entrada), w - AX + 3, y + 3);
  }
  // precio actual
  const last = V[n - 1][3], y = Y(last), up = last >= V[n - 1][0];
  ctx.setLineDash([2, 3]); ctx.strokeStyle = '#8b949e88'; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w - AX, y); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle = up ? '#26a69a' : '#ef5350'; ctx.fillRect(w - AX, y - 8, AX, 16);
  ctx.fillStyle = '#fff'; ctx.fillText(fmtP(last), w - AX + 6, y + 3);
  if (g.sen) {
    ctx.fillStyle = g.sen === 'call' ? '#26a69a' : '#ef5350'; ctx.font = 'bold 12px system-ui';
    ctx.fillText(g.sen === 'call' ? '▲ SEÑAL CALL' : '▼ SEÑAL PUT', 8, 16);
  }
}

function drawCurve(vals) {
  const cv = $('#curve'); const {ctx, w, h} = setupCanvas(cv);
  ctx.clearRect(0, 0, w, h);
  let acc = 0; const pts = [0, ...vals.map(v => (acc += v))];
  const tot = $('#curve-total');
  tot.textContent = vals.length ? (acc > 0 ? '+' : '') + money(acc) : '';
  tot.className = acc > 0 ? 'pos' : acc < 0 ? 'neg' : '';
  if (pts.length < 2) { ctx.fillStyle = '#8b949e'; ctx.font = '13px system-ui'; ctx.fillText('Aún no hay operaciones cerradas.', 12, h / 2); return; }
  const mn = Math.min(0, ...pts), mx = Math.max(0, ...pts), r = (mx - mn) || 1;
  const X = i => 8 + i * (w - 16) / (pts.length - 1), Y = v => h - 10 - (v - mn) * (h - 20) / r;
  ctx.strokeStyle = '#30363d'; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(0, Y(0)); ctx.lineTo(w, Y(0)); ctx.stroke(); ctx.setLineDash([]);
  for (let i = 1; i < pts.length; i++) {
    ctx.strokeStyle = pts[i] >= pts[i - 1] ? '#3fb950' : '#f85149'; ctx.lineWidth = 2.2;
    ctx.beginPath(); ctx.moveTo(X(i - 1), Y(pts[i - 1])); ctx.lineTo(X(i), Y(pts[i])); ctx.stroke();
    ctx.fillStyle = ctx.strokeStyle; ctx.beginPath(); ctx.arc(X(i), Y(pts[i]), 2.5, 0, 7); ctx.fill();
  }
}

function renderOps(s) {
  clockOffset = s.ahora - Date.now() / 1000;
  window._lastStatus = s;
  const g = s.grafico;
  $('.scanner').classList.toggle('paused', !s.corriendo);
  if (g && g.k !== lastScan) {
    const a = $('#sc-asset'); a.textContent = g.n; a.classList.remove('tick'); void a.offsetWidth; a.classList.add('tick');
    lastScan = g.k;
  }
  if (g) {
    $('#sc-trend').innerHTML = g.tend === 'alcista' ? '<span class="pos">▲ alcista</span>'
      : g.tend === 'bajista' ? '<span class="neg">▼ bajista</span>' : 'sin tendencia';
    $('#sc-rsi').textContent = g.rsi ?? '—';
    $('#sc-estr').textContent = g.estr || '';
    const sg = $('#sc-sig'); sg.className = 'sig ' + (g.sen || '');
    sg.textContent = g.sen ? '¡SEÑAL ' + g.sen.toUpperCase() + '!' : 'sin señal';
  }
  const c = s.ciclo || {i: 0, n: 0};
  $('#sc-bar').style.width = c.n ? (100 * c.i / c.n) + '%' : '0';
  const v = s.velocidad;
  $('#sc-cycle').textContent = s.corriendo
    ? (v ? `⚡ ${v.evals_seg} evaluaciones/seg · ${v.streams}${v.total ? '/' + v.total : ''} mercados en tiempo real${v.fallidos ? ' (' + v.fallidos + ' sin datos)' : ''} · pasada en ${v.ms_ciclo} ms · ${v.ticks.toLocaleString()} ticks recibidos`
         : 'Conectando streaming…') + (s.sesion.pausa_hasta ? ' · en pausa (solo observa)' : '')
    : 'Escáner detenido';
  const A = s.analisis;
  if (A && A.t !== window._lastWave) {
    window._lastWave = A.t;
    $('#sc-cycle').textContent = `⚡ ${A.n} mercados analizados A LA VEZ en ${A.ms} ms (${A.nucleos} núcleos) · ` + $('#sc-cycle').textContent;
    const bw = $('#board-wrap'); bw.classList.remove('wave'); void bw.offsetWidth; bw.classList.add('wave');
    setTimeout(() => bw.classList.remove('wave'), 1300);
  }
  const sw = $('.sweep'); if (sw && v) sw.style.animationDuration = Math.max(0.6, 3 - v.evals_seg / 30) + 's';
  window._lastChart = g;
  drawCurve(s.curva || []);
  renderAgents(s);
  renderFeed(s.feed || []);
  placeAgentSpiders(s);
}

function renderAgents(s) {
  const slots = Math.max(s.config.agentes_min || 3, s.abiertas.length);
  $('#ag-count').textContent = `· ${s.abiertas.length}/${slots} trabajando`;
  const now = Date.now() / 1000 + clockOffset, out = [];
  for (let i = 0; i < slots; i++) {
    const a = s.abiertas[i];
    if (!a) {
      out.push(`<div class="agent libre"><div class="av">${SPIDER_SVG()}</div><div class="body">
        <div class="t1">Agente #${i + 1} <span class="muted">libre</span></div>
        <div class="t2">${s.corriendo ? 'Esperando una señal del escáner…' : 'Descansando'}</div></div></div>`);
      continue;
    }
    const total = Math.max(1, a.vence - a.inicio), rest = Math.max(0, a.vence - now), pct = 100 * (1 - rest / total);
    const va = a.va || 'igual';
    const txt = a.estado ? '💚 ' + a.estado : va === 'gana' ? `✔ ganando (${a.ventaja ?? 0}x)` : va === 'pierde' ? '✖ perdiendo' : '= empate';
    out.push(`<div class="agent ${va}"><div class="av">${SPIDER_SVG()}</div><div class="body">
      <div class="t1"><span>Agente #${i + 1} · ${a.copia ? '👥' : '🕷️'} ${a.direccion === 'call' ? '▲' : '▼'} ${esc(a.activo)}</span><span class="live">${txt}</span></div>
      <div class="t2">${a.orb != null ? `<b class="orbc ${a.orb <= 20 ? 'lo' : a.orb <= 35 ? 'mid' : 'hi'}" title="${esc((a.orb_det || []).map(x => x[0] + ' ' + x[1] + ' (' + x[2] + ')').join(' · '))}">ORB ${a.orb}</b> · ` : ''}${a.rafaga > 1 ? `<b class="raf">🎯 ${a.entrada_n}/${a.rafaga}</b> · ` : ''}${a.conf ? `conf ${a.conf}% · ` : ''}${esc(a.estr || a.tipo)} · ${money(a.monto)} · entrada ${fmtP(a.entrada)} → ahora ${fmtP(a.actual)} · ${rest > 0 ? Math.ceil(rest) + 's' : 'cerrando…'}</div>
      <div class="bar"><div style="width:${pct}%"></div></div></div></div>`);
  }
  $('#agents').innerHTML = out.join('');
}

function renderFeed(feed) {
  if (!feed.length) return;
  const box = $('#feed'), id = f => f.t + f.k, nuevos = [];
  for (const f of feed) { if (id(f) === feedTop) break; nuevos.push(f); }
  if (!nuevos.length) return;
  feedTop = id(feed[0]);
  nuevos.reverse().forEach(f => {
    const d = document.createElement('div');
    const tr = f.tend === 'alcista' ? '<span class="up">▲</span>' : f.tend === 'bajista' ? '<span class="dn">▼</span>' : '·';
    d.innerHTML = `<span class="fs">${esc(f.t)}</span><span>${tr} ${esc(f.n)}</span><span class="fs">RSI ${f.rsi ?? '—'}</span>` +
      (f.sen ? `<span class="hit ${f.sen === 'call' ? 'up' : 'dn'}">🕷️ ¡${f.sen.toUpperCase()}!</span>` : '<span class="fs">sin señal</span>');
    box.prepend(d);
  });
  while (box.children.length > 30) box.lastChild.remove();
}

function placeAgentSpiders(s) {
  const wrap = $('#board-wrap'), vivos = new Set();
  for (const a of s.abiertas) {
    const el = tiles.get(a.key); if (!el) continue;
    vivos.add(a.id);
    let sp = agentSpiders.get(a.id);
    if (!sp) {
      sp = document.createElement('div'); sp.className = 'spider agent-sp walking';
      sp.innerHTML = '<div class="silk"></div>' + SPIDER_SVG();
      const main = $('#spider'); sp.style.left = main.style.left || '10px'; sp.style.top = main.style.top || '10px';
      wrap.appendChild(sp); agentSpiders.set(a.id, sp);
      setTimeout(() => sp.classList.remove('walking'), 1200);
    }
    const p = tilePos(el);
    requestAnimationFrame(() => { sp.style.left = (p.x + 30) + 'px'; sp.style.top = (p.y + 8) + 'px'; });
  }
  for (const [id, sp] of agentSpiders) if (!vivos.has(id)) { sp.remove(); agentSpiders.delete(id); }
}

// el punto del precio pulsa continuamente
(function loop() {
  if (!$('#view-dash').classList.contains('hidden')) drawChart(window._lastChart);
  setTimeout(() => requestAnimationFrame(loop), 80);
})();

/* ---------- ánimo: se enoja con las pérdidas ---------- */
const GRITOS = ['¡GRRR!', '¡NO PUEDE SER!', '¡ME LAS PAGARÁS!', '¡OTRA VEZ NO!', '¡AHORA SÍ ME ENOJÉ!'];
const FELIZ = ['¡JALADO!', '¡ESO!', '¡PRESA CAZADA!', '¡A LA BOLSA!'];

function say(txt, happyMsg) {
  const b = $('#bubble'); b.textContent = txt; b.classList.toggle('happy', !!happyMsg); b.classList.add('on');
  clearTimeout(b._t); b._t = setTimeout(() => b.classList.remove('on'), 1800);
}

function rage(s, key, tr) {
  const sp = $('#spider');
  if (key && tiles.get(key)) moveSpider(s, key);
  sp.classList.remove('rage'); void sp.offsetWidth; sp.classList.add('rage');
  setTimeout(() => sp.classList.remove('rage'), 1100);
  say(GRITOS[Math.floor(Math.random() * GRITOS.length)]);
  for (const el of ['#board-wrap', '.agents', '#kpi-animo']) {
    const e = $(el); if (!e) continue; e.classList.remove('shake'); void e.offsetWidth; e.classList.add('shake');
    setTimeout(() => e.classList.remove('shake'), 950);
  }
  document.body.classList.remove('rage-flash'); void document.body.offsetWidth; document.body.classList.add('rage-flash');
  setTimeout(() => document.body.classList.remove('rage-flash'), 850);
  if (navigator.vibrate) navigator.vibrate([200, 80, 200, 80, 300]);
}

function happy() { say(FELIZ[Math.floor(Math.random() * FELIZ.length)], true); }

function renderMood(s) {
  const f = s.furia || 0, sp = $('#spider');
  sp.classList.remove('mood-0', 'mood-1', 'mood-2', 'mood-3'); sp.classList.add('mood-' + f);
  const txt = {feliz: '😄 Feliz', tranquila: '😐 Tranquila', enojada: '😠 Enojada', furiosa: '🔥 Furiosa'}[s.animo] || '😐 Tranquila';
  $('#k-animo').textContent = txt;
  $('#k-exig').textContent = s.config.adaptativo ? `Exigencia nivel ${f}/3${f ? ' · solo señales fuertes' : ''}` : 'modo adaptativo apagado';
  const k = $('#kpi-animo'); k.classList.remove('m0', 'm1', 'm2', 'm3'); k.classList.add('m' + f);
  const L = s.aprendizaje || [];
  $('#learn').innerHTML = L.length ? L.map(x => `<div><span>${esc(x.t)}</span>${esc(x.msg)}</div>`).join('') : 'Aún nada. Aprende de cada pérdida.';
}

/* ---------- copytrading ---------- */
let cpTop = null;
function renderCopy(s) {
  const c = s.copy;
  if (!c) { $('#cp-stats').textContent = s.corriendo ? '· iniciando…' : '· inicia el bot'; return; }
  $('#cp-stats').textContent = c.activo ? `· ${c.mercados} mercados · ${c.vistos} operaciones vistas · ${c.traders} traders` : '· apagado';
  const minN = s.config.copy_min_ops, minWr = s.config.copy_min_wr * 100;
  $('#cp-rank').innerHTML = c.ranking.length ? c.ranking.map((t, i) => {
    const ok = t.n >= minN && t.wr >= minWr;
    return `<tr class="${ok ? 'copiable' : ''}"><td>${i + 1}</td><td>${esc(t.nombre)} <span class="muted">${esc(t.pais)}</span></td>
      <td>${t.w}/${t.n}</td><td>${t.wr}%</td><td><div class="bar"><div style="width:${t.wr}%"></div></div></td></tr>`;
  }).join('') : `<tr><td colspan="5" class="muted">Observando traders… se califican cuando vencen sus operaciones (1-5 min).</td></tr>`;
  const mood = Object.entries(c.mood || {}).slice(0, 12);
  $('#cp-mood').innerHTML = mood.length ? mood.map(([n, v]) =>
    `<div class="m"><div style="display:flex;justify-content:space-between"><span>${esc(n)}</span><span><span class="pos">${v}% ▲</span> <span class="neg">${100 - v}% ▼</span></span></div>
     <div class="mb"><div style="width:${v}%"></div></div></div>`).join('') : '<span class="muted">Esperando datos…</span>';
  // feed de operaciones de otros traders
  const box = $('#cp-feed'), feed = c.feed || [], id = f => f.t + f.nombre + f.activo + f.dir;
  const nuevos = [];
  for (const f of feed) { if (id(f) === cpTop) break; nuevos.push(f); }
  if (nuevos.length) {
    cpTop = id(feed[0]);
    nuevos.reverse().forEach(f => {
      const d = document.createElement('div');
      d.innerHTML = `<span class="fs">${esc(f.t)}</span><span class="${f.dir === 'call' ? 'up' : 'dn'}">${f.dir === 'call' ? '▲' : '▼'}</span>
        <span>${esc(f.activo)}</span><span class="${f.tipo === 'ballena' ? 'whale' : 'fs'}">${f.tipo === 'ballena' ? '🐋 ' : ''}$${f.monto}</span>
        <span class="fs">${esc(f.nombre)}</span>`;
      box.prepend(d);
    });
    while (box.children.length > 30) box.lastChild.remove();
  }
}


/* ---------- Laboratorio: simulación de todas las estrategias + IA ---------- */
function renderLab(s) {
  const S = s.sim, IA = s.ia, cfg = s.config;
  if (!S) return;
  const lista = S.por_estr || [];
  const tot = lista.reduce((a, e) => a + e.n, 0), totw = lista.reduce((a, e) => a + e.w, 0);
  $('#k-sim').textContent = tot ? `${(100 * totw / tot).toFixed(1)}%` : '—';
  $('#k-sim2').textContent = tot ? `${tot.toLocaleString()} ops virtuales · ${S.abiertas} en curso` : (S.activo ? 'Juntando datos…' : 'apagada');
  const ultimo = (S.feed || [])[0];
  $('#lab-sum').textContent = `${S.activo ? '● simulando' : '○ apagada'} · ${S.abiertas} virtuales abiertas` +
    (ultimo ? ` · último cierre ${ultimo.t}: ${ultimo.w}✔ ${ultimo.l}✖` : '') +
    ` · puerta a demo: ${Math.round(cfg.puerta_wr * 100)}% en ${cfg.puerta_n}+ ops`;
  const ia = IA ? `<div class="lab-ia"><b>🤖 IA</b> entrenada ${esc(IA.t)} con ${IA.n_ent.toLocaleString()} velas ·
      acierto en velas no vistas <b class="${IA.acc_val >= 0.55 ? 'pos' : 'neg'}">${(IA.acc_val * 100).toFixed(1)}%</b>
      · segura <b class="${IA.acc_seg >= 0.55 ? 'pos' : 'neg'}">${(IA.acc_seg * 100).toFixed(1)}%</b> (${IA.n_seg.toLocaleString()})
      <span class="muted">· mira: ${IA.top.slice(0, 4).map(t => esc(t[0])).join(', ')}</span></div>`
    : '<div class="lab-ia muted">🤖 IA: se entrena con velas reales de todos los mercados al terminar el backtest…</div>';
  const filas = lista.map(e => {
    const wr = e.n ? e.w / e.n : 0, aprob = (S.aprobadas || []).includes(e.e);
    const prog = Math.min(100, 100 * e.n / cfg.puerta_n);
    return `<div class="lab-row ${aprob ? 'ok' : ''}">
      <span class="lab-n">${e.e === 'ia' ? '🤖 ' : ''}${esc(e.nombre)}</span>
      <span class="lab-bar"><i style="width:${(wr * 100).toFixed(1)}%" class="${wr >= cfg.puerta_wr ? 'up' : wr >= 0.5 ? 'mid' : 'dn'}"></i><em style="left:${cfg.puerta_wr * 100}%"></em></span>
      <b class="${wr >= cfg.puerta_wr ? 'pos' : wr < 0.5 ? 'neg' : ''}">${(wr * 100).toFixed(1)}%</b>
      <span class="lab-cnt">${e.n.toLocaleString()} ops</span>
      <span class="lab-g ${e.g > 0 ? 'pos' : e.g < 0 ? 'neg' : ''}">${e.g > 0 ? '+' : ''}${e.g.toFixed(2)}</span>
      <span class="lab-st">${aprob ? '✅ opera en demo' : `<span class="lab-prog"><i style="width:${prog}%"></i></span>`}</span>
    </div>`;
  }).join('');
  $('#lab').innerHTML = ia + (filas || '<div class="muted small">Las estrategias aparecen aquí cuando cierren sus primeras operaciones virtuales (1-2 min).</div>');
}
