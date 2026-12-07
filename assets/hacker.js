/* =====================================================================
   MODO HACKER: todo con datos REALES del motor.
   - Cinta de precios en vivo de los mercados en streaming.
   - Terminal que imprime ticks, señales, operaciones y resultados.
   - Lluvia de datos de fondo hecha con nombres y precios reales.
   ===================================================================== */
const Hacker = (() => {
  let pool = [];

  // ---------------- terminal
  const term = () => document.getElementById('term');
  const queue = [];
  let typing = false, prevPrices = {}, lastLogKey = null, lastTradeTerm = null;
  function out(txt, cls = '') { queue.push({txt, cls}); if (queue.length > 60) queue.splice(0, queue.length - 60); pump(); }
  function pump() {
    if (typing || !queue.length || !term()) return;
    typing = true;
    const {txt, cls} = queue.shift();
    const line = document.createElement('div'); line.className = cls; term().appendChild(line);
    let i = 0; const speed = queue.length > 10 ? 6 : 2;
    (function type() {
      line.textContent = txt.slice(0, i += speed) + (i < txt.length ? '█' : '');
      if (i < txt.length) setTimeout(type, 8);
      else { typing = false; const t = term(); while (t.children.length > 120) t.firstChild.remove(); t.scrollTop = t.scrollHeight; pump(); }
    })();
  }
  const ts = () => new Date().toLocaleTimeString('es-PE', {hour12: false});
  const fp = v => Math.abs(v) >= 100 ? v.toFixed(2) : v.toFixed(5);

  // ---------------- cinta de precios
  function ticker(s) {
    const el = document.getElementById('tape'); if (!el) return;
    const P = s.precios || {}, keys = Object.keys(P);
    if (!keys.length) { el.innerHTML = '<span class="muted">Esperando precios en vivo…</span>'; return; }
    let html = '';
    for (const k of keys) {
      const [p, ch] = P[k], prev = prevPrices[k], dir = prev == null ? '' : p > prev ? 'up' : p < prev ? 'dn' : '';
      html += `<span class="tk ${dir}"><b>${k.replace('M:', '')}</b> ${fp(p)} <i class="${ch >= 0 ? 'pos' : 'neg'}">${ch >= 0 ? '▲' : '▼'}${Math.abs(ch).toFixed(3)}%</i></span>`;
    }
    const inner = el.querySelector('.tape-in');
    if (inner) inner.innerHTML = html + html; else el.innerHTML = `<div class="tape-in">${html}${html}</div>`;
  }

  // ---------------- sincronizar con el motor
  let started = false;
  function update(s) {
    if (!s || !s.conectado) return;
    if (!started) {
      started = true;
      out(`[${ts()}] root@spider-net:~# ./iqbot --demo --stream --furia=${s.furia}`, 'hi');
      out(`[${ts()}] conectado a IQ Option · cuenta ${s.modo} · ${s.email}`, 'ok');
    }
    ticker(s);
    const P = s.precios || {};
    // ticks reales: imprime los mercados que se movieron
    const moved = Object.entries(P).filter(([k, [p]]) => prevPrices[k] != null && p !== prevPrices[k]);
    moved.slice(0, 3).forEach(([k, [p, ch]]) => {
      const up = p > prevPrices[k];
      out(`[${ts()}] tick ${k.replace('M:', '').padEnd(14)} ${fp(p).padStart(11)}  ${up ? '▲' : '▼'} ${(ch >= 0 ? '+' : '') + ch.toFixed(4)}%`, up ? 'up' : 'dn');
    });
    for (const [k, [p]] of Object.entries(P)) prevPrices[k] = p;
    pool = Object.entries(P).map(([k, [p, ch]]) => `${k.replace('M:', '')} ${fp(p)} ${ch >= 0 ? '▲' : '▼'}`).concat(pool.slice(0, 6));
    if (pool.length > 60) pool.length = 60;
    // registro real del motor
    const logs = s.logs || [];
    const idx = lastLogKey ? logs.findIndex(l => l.t + l.msg === lastLogKey) : logs.length - 4;
    logs.slice(Math.max(0, idx + 1)).forEach(l => {
      const cls = l.level === 'ok' ? 'ok' : l.level === 'err' ? 'err' : l.level === 'warn' ? 'warn' : '';
      out(`[${l.t}] ${l.msg}`, cls);
    });
    if (logs.length) lastLogKey = logs[logs.length - 1].t + logs[logs.length - 1].msg;
    const v = s.velocidad;
    if (v && Math.random() < 0.15) out(`[${ts()}] scan ${v.streams} feeds · ${v.evals_seg} eval/s · ${v.ms_ciclo}ms/pasada · ${v.ticks} ticks`, 'dim');
  }

  return {update};
})();
