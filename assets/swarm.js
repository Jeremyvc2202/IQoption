/* =====================================================================
   ENJAMBRE: arañas vivas que caminan por toda la pantalla.
   Cada una reacciona a datos REALES del motor:
   - Escáner: corre al mercado que se está analizando en ese instante.
   - Agentes: una por operación abierta; se planta en el mercado y lo "jala".
   - Exploradoras: recorren mercados activos mostrando su precio en vivo.
   - Ganancia: una araña recoge la moneda y la arrastra hasta el resultado.
   - Pérdida: todas se ponen rojas, tiemblan y se dispersan furiosas.
   ===================================================================== */
const Swarm = (() => {
  const cv = document.createElement('canvas');
  cv.id = 'swarm';
  document.body.appendChild(cv);
  const ctx = cv.getContext('2d');
  let W = 0, H = 0, dpr = 1, last = performance.now(), S = null, rageUntil = 0;
  const spiders = [], particles = [], coins = [];

  function resize() {
    dpr = window.devicePixelRatio || 1; W = innerWidth; H = innerHeight;
    cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px';
  }
  addEventListener('resize', resize); resize();

  const rnd = (a, b) => a + Math.random() * (b - a);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  // ------------------------------------------------------------ araña
  class Spider {
    constructor(role, size, color) {
      this.role = role; this.size = size; this.color = color;
      this.x = rnd(80, W - 80); this.y = rnd(120, H - 80);
      this.a = rnd(0, 6.28); this.v = 0; this.max = role === 'scanner' ? 300 : role === 'agent' ? 260 : 170; this.lastT = 0;
      this.tx = this.x; this.ty = this.y; this.mode = 'wander'; this.label = ''; this.sub = ''; this.say = ''; this.sayT = 0;
      this.pull = null; this.carry = null; this.key = null; this.idle = 0; this.phase = rnd(0, 6.28);
      this.legs = [];
      for (let i = 0; i < 8; i++) {
        const side = i < 4 ? -1 : 1, k = i % 4;
        const ang = side * (0.55 + k * 0.42), reach = size * (2.0 + (k === 1 || k === 2 ? 0.35 : 0));
        this.legs.push({side, k, ang, reach, fx: this.x, fy: this.y, ox: this.x, oy: this.y, t: 1, grp: (k + (side > 0 ? 1 : 0)) % 2});
      }
    }
    goto(x, y, mode = 'go') { this.tx = x; this.ty = y; this.mode = mode; }
    speak(t, ms = 1600) { this.say = t; this.sayT = performance.now() + ms; }
    update(dt, now) {
      const angry = now < rageUntil;
      // objetivo según el modo
      if (this.mode === 'wander' && Math.hypot(this.tx - this.x, this.ty - this.y) < 20) {
        this.idle -= dt;
        if (this.idle <= 0) { this.tx = rnd(40, W - 40); this.ty = rnd(90, H - 40); this.idle = rnd(0.3, 2.2); }
      }
      if (angry && this.mode !== 'carry') {
        if (Math.random() < dt * 3) { this.tx = rnd(40, W - 40); this.ty = rnd(90, H - 40); }
      }
      const dx = this.tx - this.x, dy = this.ty - this.y, d = Math.hypot(dx, dy);
      const want = Math.atan2(dy, dx);
      let da = ((want - this.a + Math.PI * 3) % (Math.PI * 2)) - Math.PI;
      this.a += clamp(da, -8 * dt, 8 * dt) + (Math.sin(now / 500 + this.phase) * 0.6 * dt);
      const max = this.max * (angry ? 1.9 : 1) * (this.carry ? 0.75 : 1);
      const target = d > 6 ? Math.min(max, d * 3.2) : 0;
      this.v += (target - this.v) * Math.min(1, dt * 6);
      this.x += Math.cos(this.a) * this.v * dt; this.y += Math.sin(this.a) * this.v * dt;
      this.x = clamp(this.x, 10, W - 10); this.y = clamp(this.y, 10, H - 10);
      // patas: cada pie queda plantado hasta que se aleja; pasos alternados (marcha de araña)
      const stepping = [0, 0];
      for (const L of this.legs) if (L.t < 1) stepping[L.grp]++;
      for (const L of this.legs) {
        const ia = this.a + L.ang, ix = this.x + Math.cos(ia) * L.reach + Math.cos(this.a) * this.v * 0.06,
          iy = this.y + Math.sin(ia) * L.reach + Math.sin(this.a) * this.v * 0.06;
        const far = Math.hypot(ix - L.fx, iy - L.fy);
        if (far > L.reach * 1.6) { L.fx = ix; L.fy = iy; L.t = 1; continue; }   // nunca deja patas atrás
        if (L.t >= 1) {
          if (far > this.size * 1.3 && (!stepping[1 - L.grp] || far > this.size * 2.4)) {
            L.ox = L.fx; L.oy = L.fy; L.nx = ix; L.ny = iy; L.t = 0; stepping[L.grp]++;
          }
        } else {
          L.t = Math.min(1, L.t + dt * (angry ? 16 : 12));
          const e = L.t * L.t * (3 - 2 * L.t);
          L.fx = L.ox + (L.nx - L.ox) * e; L.fy = L.oy + (L.ny - L.oy) * e;
        }
      }
      if (this.carry) { this.carry.x = this.x + Math.cos(this.a) * this.size * 1.8; this.carry.y = this.y + Math.sin(this.a) * this.size * 1.8; }
    }
    draw(now) {
      const angry = now < rageUntil, sz = this.size;
      const col = angry ? '#ff4d4d' : this.color;
      ctx.save();
      // hilo de jalar el mercado
      if (this.pull) {
        const r = this.pull.getBoundingClientRect();
        if (r.width) {
          const px = r.left + r.width / 2, py = r.top + r.height / 2, tug = Math.sin(now / 90) * 4;
          ctx.strokeStyle = col + 'aa'; ctx.lineWidth = 1.2; ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(this.x, this.y);
          ctx.quadraticCurveTo((this.x + px) / 2 + tug, (this.y + py) / 2 - 18, px, py); ctx.stroke(); ctx.setLineDash([]);
        }
      }
      // patas con rodilla
      ctx.strokeStyle = col; ctx.lineWidth = Math.max(1.2, sz / 6); ctx.lineCap = 'round';
      for (const L of this.legs) {
        const hx = this.x + Math.cos(this.a + L.side * 1.57) * sz * 0.35, hy = this.y + Math.sin(this.a + L.side * 1.57) * sz * 0.35;
        const mx = (hx + L.fx) / 2, my = (hy + L.fy) / 2, len = Math.hypot(L.fx - hx, L.fy - hy);
        const lift = L.t < 1 ? Math.sin(L.t * Math.PI) * sz * 0.8 : 0;
        const nx = -(L.fy - hy) / (len || 1) * L.side, ny = (L.fx - hx) / (len || 1) * L.side;
        const kx = mx + nx * (sz * 0.9 + lift) * -1, ky = my + ny * (sz * 0.9 + lift) * -1 - lift * 0.4;
        ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(kx, ky); ctx.lineTo(L.fx, L.fy); ctx.stroke();
      }
      // cuerpo
      const jx = angry ? rnd(-1.5, 1.5) : 0, jy = angry ? rnd(-1.5, 1.5) : 0;
      ctx.translate(this.x + jx, this.y + jy); ctx.rotate(this.a);
      ctx.shadowColor = col; ctx.shadowBlur = angry ? 18 : 10;
      ctx.fillStyle = '#0b0f14'; ctx.strokeStyle = col; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.ellipse(-sz * 0.75, 0, sz * 1.05, sz * 0.8, 0, 0, 7); ctx.fill(); ctx.stroke();
      ctx.beginPath(); ctx.ellipse(sz * 0.45, 0, sz * 0.55, sz * 0.5, 0, 0, 7); ctx.fill(); ctx.stroke();
      ctx.shadowBlur = 0;
      // marca en el abdomen y ojos
      ctx.strokeStyle = col; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(-sz * 1.2, 0); ctx.lineTo(-sz * 0.3, 0); ctx.moveTo(-sz * 0.75, -sz * 0.4); ctx.lineTo(-sz * 0.75, sz * 0.4); ctx.stroke();
      ctx.fillStyle = angry ? '#ff2020' : col;
      ctx.beginPath(); ctx.arc(sz * 0.75, -sz * 0.2, sz * 0.12 + 0.6, 0, 7); ctx.arc(sz * 0.75, sz * 0.2, sz * 0.12 + 0.6, 0, 7); ctx.fill();
      if (angry || (S && S.furia >= 2)) {
        ctx.strokeStyle = '#ff4d4d'; ctx.lineWidth = 1.3;
        ctx.beginPath(); ctx.moveTo(sz * 0.55, -sz * 0.45); ctx.lineTo(sz * 0.85, -sz * 0.3); ctx.moveTo(sz * 0.55, sz * 0.45); ctx.lineTo(sz * 0.85, sz * 0.3); ctx.stroke();
      }
      ctx.restore();
      // etiqueta HUD con datos reales
      if (this.label) {
        ctx.font = '11px Consolas, monospace'; const t = this.label, w = ctx.measureText(t).width;
        const lx = this.x + sz * 1.6, ly = this.y - sz * 1.6;
        ctx.fillStyle = '#000c'; ctx.fillRect(lx - 4, ly - 12, w + 8, this.sub ? 28 : 16);
        ctx.strokeStyle = col + '88'; ctx.strokeRect(lx - 4, ly - 12, w + 8, this.sub ? 28 : 16);
        ctx.fillStyle = col; ctx.fillText(t, lx, ly);
        if (this.sub) { ctx.fillStyle = this.subColor || '#8b949e'; ctx.fillText(this.sub, lx, ly + 13); }
        ctx.strokeStyle = col + '55'; ctx.beginPath(); ctx.moveTo(this.x, this.y); ctx.lineTo(lx - 4, ly + 2); ctx.stroke();
      }
      if (this.say && now < this.sayT) {
        ctx.font = 'bold 13px system-ui'; const w = ctx.measureText(this.say).width;
        const bx = this.x - w / 2 - 8, by = this.y - sz * 3.2 - 22;
        ctx.fillStyle = angry || this.say.includes('GRR') ? '#f85149' : '#3fb950';
        ctx.beginPath(); ctx.roundRect ? ctx.roundRect(bx, by, w + 16, 22, 10) : ctx.rect(bx, by, w + 16, 22); ctx.fill();
        ctx.fillStyle = angry || this.say.includes('GRR') ? '#fff' : '#0d1117'; ctx.fillText(this.say, bx + 8, by + 15);
      }
    }
  }

  // ------------------------------------------------------------ población
  const scanner = new Spider('scanner', 9, '#3fb950'); scanner.label = 'SCANNER';
  spiders.push(scanner);
  const explorers = [];
  for (let i = 0; i < 3; i++) { const e = new Spider('explorer', 6.5, ['#58a6ff', '#a371f7', '#39d0d8'][i]); explorers.push(e); spiders.push(e); }
  const agents = new Map(); // trade id -> spider

  function rectCenter(el) {
    const r = el.getBoundingClientRect();
    if (!r.width && !r.height) return null;
    // si el cuadro está fuera del área visible del tablero, se queda en el borde
    const wrap = document.getElementById('board-wrap');
    let x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (wrap && wrap.contains(el)) { const w = wrap.getBoundingClientRect(); x = clamp(x, w.left + 10, w.right - 10); y = clamp(y, w.top + 10, w.bottom - 10); }
    return {x: clamp(x, 10, W - 10), y: clamp(y, 10, H - 10)};
  }

  function priceTxt(key) {
    const p = S && S.precios && S.precios[key];
    if (!p) return ['', '#8b949e'];
    const v = p[0], ch = p[1];
    return [`${Math.abs(v) >= 100 ? v.toFixed(2) : v.toFixed(5)}  ${ch >= 0 ? '▲' : '▼'}${Math.abs(ch).toFixed(3)}%`, ch >= 0 ? '#3fb950' : '#f85149'];
  }

  // ------------------------------------------------------------ sincronizar con el motor
  function update(s) {
    S = s;
    if (!s || !s.conectado) return;
    // escáner -> mercado en análisis
    if (s.corriendo && s.escaneando && tiles.get(s.escaneando)) {
      const c = rectCenter(tiles.get(s.escaneando));
      const nowT = performance.now();
      if (c && !scanner.carry && !scanner.fetching && (nowT - scanner.lastT > 1400 || Math.hypot(scanner.x - scanner.tx, scanner.y - scanner.ty) < 20)) {
        scanner.lastT = nowT;
        scanner.goto(c.x, c.y, 'go'); scanner.key = s.escaneando;
        const [p, col] = priceTxt(s.escaneando);
        scanner.label = '⌖ ' + s.escaneando.replace('M:', ''); scanner.sub = p || (s.grafico ? 'RSI ' + s.grafico.rsi : ''); scanner.subColor = col;
      }
    } else if (!scanner.carry && !scanner.fetching) { scanner.mode = 'wander'; scanner.label = s.corriendo ? 'SCANNER' : 'SCANNER · OFF'; scanner.sub = ''; }
    // agentes: uno por operación abierta
    const vivos = new Set();
    for (const a of s.abiertas || []) {
      vivos.add(a.id);
      let sp = agents.get(a.id);
      if (!sp) {
        sp = new Spider('agent', 8, a.copia ? '#d29922' : '#3fb950');
        sp.x = scanner.x; sp.y = scanner.y; sp.speak(a.direccion === 'call' ? '¡A POR ÉL! ▲' : '¡A POR ÉL! ▼', 1300);
        agents.set(a.id, sp); spiders.push(sp);
      }
      const el = tiles.get(a.key);
      if (el && !sp.fetching && !sp.carry) { const c = rectCenter(el); if (c) sp.goto(c.x + 26, c.y - 18, 'pull'); sp.pull = el; }
      sp.color = a.va === 'gana' ? '#3fb950' : a.va === 'pierde' ? '#f85149' : '#d29922';
      const rest = Math.max(0, Math.ceil(a.vence - (s.ahora || Date.now() / 1000)));
      sp.label = `${a.direccion === 'call' ? '▲' : '▼'} ${a.activo}${a.rafaga > 1 ? ' 🎯' + a.entrada_n + '/' + a.rafaga : ''}${a.orb != null ? ' · ORB ' + a.orb : a.conf ? ' · ' + a.conf + '%' : ''}`;
      sp.sub = `${a.va === 'gana' ? '✔ GANANDO' : a.va === 'pierde' ? '✖ PERDIENDO' : '= PAR'} ${a.ventaja != null ? a.ventaja + 'x' : ''} · ${rest}s`;
      sp.subColor = sp.color;
    }
    for (const [id, sp] of agents) if (!vivos.has(id)) {
      sp.pull = null; sp.label = ''; if (!sp.carry && !sp.fetching) sp.mode = 'wander';
      const bye = () => { if (sp.carry || sp.fetching) return setTimeout(bye, 1500); const i = spiders.indexOf(sp); if (i >= 0) spiders.splice(i, 1); };
      setTimeout(bye, 6000);
      agents.delete(id);
    }
    // exploradoras: visitan mercados activos reales y muestran su precio
    const activos = [...tiles.entries()].filter(([k, el]) => el.classList.contains('activo') && !el.classList.contains('hidden'));
    for (const e of explorers) {
      if (e.carry || e.fetching) continue;
      if (!s.corriendo) { e.mode = 'wander'; e.label = ''; continue; }
      if (Math.random() < 0.12 && activos.length && Math.hypot(e.x - e.tx, e.y - e.ty) < 30) {
        const [k, el] = activos[Math.floor(Math.random() * activos.length)];
        const c = rectCenter(el);
        if (c) { e.goto(c.x + rnd(-20, 20), c.y + rnd(-10, 10), 'go'); e.key = k; }
      }
      if (e.key) {
        const [p, col] = priceTxt(e.key); e.label = e.key.replace('M:', ''); e.sub = p; e.subColor = col;
      }
    }
  }

  // ------------------------------------------------------------ eventos de resultado
  function result(tr, el) {
    if (tr.ganancia > 0 && el) {
      const c = rectCenter(el) || {x: W / 2, y: H / 2};
      // la araña más cercana va por la moneda
      let best = scanner, bd = 1e9;
      for (const sp of spiders) { const d = Math.hypot(sp.x - c.x, sp.y - c.y); if (d < bd && !sp.carry) { bd = d; best = sp; } }
      const coin = {x: c.x, y: c.y, txt: '+$' + tr.ganancia.toFixed(2), state: 'wait', t: 0};
      coins.push(coin);
      best.goto(c.x, c.y, 'fetch'); best.fetching = coin; best.speak('¡MÍA!', 900);
      burst(c.x, c.y, '#3fb950', 26);
    } else if (tr.ganancia < 0) {
      rageUntil = performance.now() + 2600;
      const msgs = ['¡GRRR!', '¡ME LAS PAGARÁS!', '¡OTRA VEZ NO!', '¡FURIA!', '¡AHORA SÍ!'];
      spiders.forEach((sp, i) => i % 2 === 0 && sp.speak(msgs[Math.floor(Math.random() * msgs.length)], 1500));
      if (el) { const c = rectCenter(el); if (c) burst(c.x, c.y, '#f85149', 30); }
    }
  }

  function burst(x, y, col, n) {
    for (let i = 0; i < n; i++) {
      const a = rnd(0, 6.28), v = rnd(60, 260);
      particles.push({x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: rnd(0.5, 1.1), col, ch: '01$▲▼'[Math.floor(rnd(0, 5))]});
    }
  }

  // ------------------------------------------------------------ bucle de animación
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    const dash = document.getElementById('view-dash');
    if (dash && !dash.classList.contains('hidden') && document.body.classList.contains('swarm-on')) {
      // monedas: recogida y arrastre hasta "Resultado sesión"
      for (const sp of spiders) {
        if (sp.fetching && Math.hypot(sp.x - sp.fetching.x, sp.y - sp.fetching.y) < 14) {
          sp.carry = sp.fetching; sp.fetching = null; sp.carry.state = 'carry';
          const k = document.getElementById('k-sesion'); const r = k.getBoundingClientRect();
          sp.goto(r.left + r.width / 2, r.top + r.height / 2, 'carry'); sp.speak('¡JALANDO GANANCIA!', 1400);
        }
        if (sp.carry) {
          const k = document.getElementById('k-sesion').getBoundingClientRect();
          sp.tx = k.left + k.width / 2; sp.ty = k.top + k.height / 2;
          if (Math.hypot(sp.x - sp.tx, sp.y - sp.ty) < 16) {
            burst(sp.x, sp.y, '#3fb950', 40); sp.carry.state = 'done'; sp.carry = null; sp.mode = 'wander'; sp.speak('¡A LA BOLSA! 💰', 1200);
            const kpi = document.getElementById('k-sesion').closest('.kpi'); kpi.classList.remove('bump'); void kpi.offsetWidth; kpi.classList.add('bump');
          }
        }
      }
      for (let i = coins.length - 1; i >= 0; i--) {
        const c = coins[i]; if (c.state === 'done') { coins.splice(i, 1); continue; }
        c.t += dt;
        ctx.save(); ctx.font = 'bold 13px system-ui'; const w = ctx.measureText(c.txt).width;
        ctx.shadowColor = '#3fb950'; ctx.shadowBlur = 16 + Math.sin(c.t * 8) * 6; ctx.fillStyle = '#3fb950';
        ctx.beginPath(); ctx.roundRect ? ctx.roundRect(c.x - w / 2 - 8, c.y - 11, w + 16, 22, 11) : ctx.rect(c.x - w / 2 - 8, c.y - 11, w + 16, 22); ctx.fill();
        ctx.shadowBlur = 0; ctx.fillStyle = '#0d1117'; ctx.fillText(c.txt, c.x - w / 2, c.y + 5); ctx.restore();
        if (c.t > 12) coins.splice(i, 1);
      }
      for (const sp of spiders) { sp.update(dt, now); sp.draw(now); }
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i]; p.life -= dt; if (p.life <= 0) { particles.splice(i, 1); continue; }
        p.x += p.vx * dt; p.y += p.vy * dt; p.vx *= 0.96; p.vy = p.vy * 0.96 + 40 * dt;
        ctx.globalAlpha = Math.min(1, p.life * 1.5); ctx.fillStyle = p.col; ctx.font = '12px Consolas'; ctx.fillText(p.ch, p.x, p.y);
      }
      ctx.globalAlpha = 1;
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  return {update, result, get on() { return document.body.classList.contains('swarm-on'); }};
})();
