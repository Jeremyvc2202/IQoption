<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trading Bot · IQ Option Demo</title>
<link rel="stylesheet" href="assets/app.css">
</head>
<body>
<header class="top">
  <div class="brand">◆ Trading Bot <span class="tag demo">MODO DEMO</span></div>
  <div class="top-r">
    <span id="d-email" class="muted small-txt"></span>
    <button id="btn-start" class="btn primary sm">▶ Iniciar</button>
    <button id="btn-stop" class="btn danger sm">■ Detener</button>
    <button id="btn-logout" class="btn ghost sm">Salir</button>
    <button id="tg-swarm" class="tg on" title="Arañas vivas por toda la pantalla">🕷️</button>
    <div id="engine" class="engine off">Motor: desconectado</div>
  </div>
</header>
<div id="tape" class="tape"></div>

<!-- LOGIN -->
<section id="view-login" class="center hidden">
  <form id="form-login" class="card login">
    <h1>Ingresar a IQ Option</h1>
    <p class="muted">El bot operará solo en tu <b>cuenta de práctica (demo)</b>. Tu contraseña no se guarda en disco.</p>
    <label>Correo<input type="email" name="email" required autocomplete="username"></label>
    <label>Contraseña<input type="password" name="password" required autocomplete="current-password"></label>
    <div id="box-2fa" class="hidden">
      <label>Código SMS (2FA)<input name="codigo" inputmode="numeric"></label>
    </div>
    <button class="btn primary" type="submit">Conectar</button>
    <p id="login-msg" class="msg"></p>
  </form>
</section>

<!-- DASHBOARD -->
<main id="view-dash" class="hidden">
  <div class="kpis">
    <div class="kpi k-blue"><span>Saldo demo</span><b id="k-saldo">—</b></div>
    <div class="kpi k-green"><span>Resultado sesión</span><b id="k-sesion">—</b><small id="k-seguro" class="muted"></small></div>
    <div class="kpi"><span>Operaciones (G/P)</span><b id="k-ops">—</b></div>
    <div class="kpi"><span>Acierto histórico</span><b id="k-acierto">—</b></div>
    <div class="kpi k-purple"><span>🧪 Simulación</span><b id="k-sim">—</b><small id="k-sim2" class="muted"></small></div>
    <div class="kpi hidden"><span>Mercados ganadores</span><b id="k-mercados">—</b></div>
    <div class="kpi"><span>Estado</span><b id="k-estado">—</b></div>
    <div class="kpi" id="kpi-animo"><span>Ánimo</span><b id="k-animo">—</b><small id="k-exig" class="muted"></small></div>
  </div>

  <div id="modulos" class="modulos"></div>
  <nav class="tabs">
    <button class="tab on" data-tab="panel">Panel</button>
    <button class="tab" data-tab="hist">Historial</button>
    <button class="tab" data-tab="cfg">Configuración</button>
    <button class="tab" data-tab="learn">Aprendizaje</button>
  </nav>

  <section class="pane on" id="pane-panel">
    <div class="col">
      <div class="card scanner">
        <div class="sc-head">
          <div class="radar"><div class="sweep"></div><i class="blip b1"></i><i class="blip b2"></i><i class="blip b3"></i></div>
          <div class="sc-info">
            <div class="sc-label">ESCÁNER SIMULTÁNEO · TODOS LOS MERCADOS A LA VEZ · destacado:</div>
            <div class="sc-asset" id="sc-asset">—</div>
            <div class="sc-meta"><span id="sc-trend">—</span> · RSI <b id="sc-rsi">—</b> · <span id="sc-sig" class="sig">sin señal</span> <span id="sc-estr" class="chip"></span></div>
            <div class="sc-prog"><div id="sc-bar"></div></div>
            <div class="sc-cycle muted" id="sc-cycle">—</div>
          </div>
        </div>
        <canvas id="chart" height="130"></canvas>
        <div id="votos" class="votos"></div>
        <div class="claros-h">🎯 Mercados claros ahora <span id="claros-n" class="muted"></span></div>
        <div id="claros" class="claros"></div>
      </div>
      <div class="card agents">
        <h2>Agentes <span class="muted" id="ag-count"></span></h2>
        <div id="agents"></div>
      </div>
    </div>
    <div class="col">
      <div class="card board-card">
        <div class="board-head">
          <h2>Mercados en juego <span id="board-count" class="muted"></span></h2>
          <div id="radar-sum" class="radar-sum"></div>
          <div class="legend">
            <span><i class="dot activo"></i>Vigilando</span>
            <span><i class="dot operando"></i>Operando</span>
            <label class="chk"><input type="checkbox" id="hide-closed"> Ver todos</label>
          </div>
        </div>
        <div id="bt-status" class="spider-status muted">Backtest pendiente…</div>
        <div class="board-wrap" id="board-wrap">
          <div id="board"></div>
      <div id="spider" class="spider" aria-hidden="true">
        <div class="silk"></div>
        <div class="bubble" id="bubble"></div>
        <svg viewBox="0 0 64 64" width="46" height="46">
          <g class="legs l" stroke="#c9d1d9" stroke-width="2.4" fill="none" stroke-linecap="round">
            <path d="M26 30 Q14 20 6 24"/><path d="M26 33 Q12 30 4 36"/>
            <path d="M26 36 Q12 40 6 50"/><path d="M27 39 Q18 48 14 58"/>
          </g>
          <g class="legs r" stroke="#c9d1d9" stroke-width="2.4" fill="none" stroke-linecap="round">
            <path d="M38 30 Q50 20 58 24"/><path d="M38 33 Q52 30 60 36"/>
            <path d="M38 36 Q52 40 58 50"/><path d="M37 39 Q46 48 50 58"/>
          </g>
          <ellipse cx="32" cy="40" rx="9" ry="11" fill="#1f2630" stroke="#c9d1d9" stroke-width="1.5"/>
          <circle cx="32" cy="26" r="7" fill="#1f2630" stroke="#c9d1d9" stroke-width="1.5"/>
          <circle class="eye" cx="29.5" cy="25" r="1.6" fill="#3fb950"/><circle class="eye" cx="34.5" cy="25" r="1.6" fill="#3fb950"/>
          <path class="brow" d="M27 21.5 L31 23.5 M37 21.5 L33 23.5" stroke="#f85149" stroke-width="1.6" stroke-linecap="round"/>
          <path d="M28 40 L36 40 M32 36 L32 44" stroke="#3fb950" stroke-width="1.6"/>
        </svg>
      </div>
        </div>
      </div>
      <div class="card lab-card">
        <div class="lab-head">
          <h2>🧪 Laboratorio · estrategias e IA en simulación</h2>
          <span id="lab-sum" class="muted small-txt"></span>
        </div>
        <div id="lab" class="lab"></div>
      </div>
    </div>
  </section>

  <section class="pane" id="pane-hist">
    <div class="card scroll">
      <h2>Curva de ganancias (demo) <b id="curve-total"></b></h2>
      <canvas id="curve" height="110"></canvas>
      <h2 style="margin-top:12px">Historial de operaciones</h2>
      <table>
        <thead><tr><th>Fecha</th><th>Activo</th><th>Dirección</th><th>Monto</th><th>Exp.</th><th>RSI</th><th>Resultado</th><th>G/P</th><th>Origen</th></tr></thead>
        <tbody id="trades"></tbody>
      </table>
    </div>
    <div class="card scroll">
      <h2>Registro del motor</h2>
      <div id="logs" class="logs"></div>
      <h2 style="margin-top:12px">Actividad del escáner</h2>
      <div id="feed" class="feed"></div>
    </div>
  </section>

  <section class="pane" id="pane-cfg">
    <form id="form-config" class="card scroll">
      <h2>Configuración</h2>
      <h3 class="sec">🧪 Backtest (solo mercados ganadores)</h3>
      <div class="row">
        <label>Estrategia<select name="estrategia">
          <option value="auto">Automática (la mejor por mercado)</option>
          <option value="pro_signal">Tu script PRO SIGNAL (EMA 9/21)</option>
          <option value="tendencia">Tendencia EMA+RSI</option>
          <option value="reversion">Reversión Bollinger</option>
          <option value="rechazo">Vela de rechazo</option>
          <option value="agotamiento">Agotamiento 4 velas</option>
          <option value="impulso">Impulso 3 velas</option>
        </select></label>
        <label>Solo mercados ganadores<select name="solo_ganadores"><option value="1">Sí (recomendado)</option><option value="0">No (opera todo)</option></select></label>
        <label>Mín. señales en backtest<input name="bt_min_ops" type="number" min="1"></label>
        <label>Mín. acierto backtest (0-1)<input name="bt_min_wr" type="number" step="0.01" min="0.5" max="1"></label>
        <label>Máx. prob. de suerte<input name="bt_max_p" type="number" step="0.001" min="0" max="0.2"></label>
      </div>
      <h3 class="sec">Operación</h3>
      <label>Activos (TODOS = todos los mercados abiertos, o lista separada por comas)<input name="activos"></label>
      <div class="row">
        <label>Payout mínimo (%)<input name="min_payout" type="number" min="0" max="100"></label>
        <label>Operaciones simultáneas<input name="max_simultaneas" type="number" min="1" max="50"></label>
        <label>Mercados a vigilar<input name="max_mercados" type="number" min="1" max="500"></label>
        <label>Simulación (medir todas)<select name="simulacion"><option value="1">Sí</option><option value="0">No</option></select></label>
        <label>Puerta a demo<select name="puerta"><option value="0">No (opera todo)</option><option value="1">Sí (solo aprobadas)</option></select></label>
        <label>Seguro de ganancias<select name="proteger"><option value="1">Sí</option><option value="0">No</option></select></label>
        <label>Asegurar desde USD<input name="proteger_desde" type="number" step="0.5" min="0.5"></label>
        <label>Devolver % del pico<input name="proteger_pct" type="number" step="0.05" min="0.05" max="0.9"></label>
        <label>Puerta: mín. operaciones<input name="puerta_n" type="number" min="50"></label>
        <label>Puerta: mín. acierto (0-1)<input name="puerta_wr" type="number" step="0.01" min="0.5" max="1"></label>
        <label>Modo agresivo (todo el capital)<select name="agresivo"><option value="1">Sí</option><option value="0">No</option></select></label>
        <label>Capital invertido a la vez (0-1)<input name="exposicion_max" type="number" step="0.05" min="0.05" max="1"></label>
        <label>Máx. por operación (fracción del saldo)<input name="monto_max_pct" type="number" step="0.05" min="0.02" max="1"></label>
        <label>Freno: pérdida máx. (fracción del saldo inicial)<input name="freno_pct" type="number" step="0.05" min="0.05" max="1"></label>
        <label>ORB: riesgo máx. para operar (0-100)<input name="orb_max" type="number" min="0" max="100"></label>
        <label>ORB: riesgo máx. para ráfaga<input name="orb_rafaga" type="number" min="0" max="100"></label>
        <label>Ráfaga máx. (entradas en la mejor señal)<input name="rafaga_max" type="number" min="1" max="10"></label>
        <label>Máx. por familia y dirección<input name="max_por_familia" type="number" min="1" max="20"></label>
      </div>
      <div class="row">
        <label>Modo rápido<select name="modo_rapido"><option value="1">Sí (más operaciones)</option><option value="0">No (solo cruces)</option></select></label>
        <label>Cerrar en verde al toque<select name="cerrar_en_verde"><option value="1">Sí</option><option value="0">No</option></select></label>
        <label>Ventaja mínima para cerrar (x)<input name="verde_umbral" type="number" step="0.1" min="0"></label>
      </div>
      <div class="row">
        <label>Monto USD<input name="monto" type="number" step="0.01" min="1"></label>
        <label>Expiración (min)<input name="expiracion" type="number" min="1" max="15"></label>
        <label>Vela (seg)<select name="timeframe"><option>60</option><option>300</option></select></label>
      </div>
      <div class="row">
        <label>EMA rápida<input name="ema_rapida" type="number" min="2"></label>
        <label>EMA lenta<input name="ema_lenta" type="number" min="3"></label>
        <label>RSI periodo<input name="rsi_periodo" type="number" min="2"></label>
      </div>
      <div class="row">
        <label>RSI bajo<input name="rsi_bajo" type="number"></label>
        <label>RSI alto<input name="rsi_alto" type="number"></label>
        <label>Máx. operaciones<input name="max_operaciones" type="number" min="1"></label>
      </div>
      <div class="row">
        <label>Stop loss USD<input name="stop_loss" type="number" step="0.01"></label>
        <label>Take profit USD<input name="take_profit" type="number" step="0.01"></label>
        <label>Pérdidas seguidas<input name="max_perdidas_seguidas" type="number" min="1"></label>
      </div>
      <div class="row">
        <label>Pausa tras pérdidas (seg)<input name="pausa_tras_perdidas" type="number" min="0"></label>
        <label>EMA tendencia (0 = sin filtro)<input name="tendencia" type="number" min="0"></label>
      </div>
      <h2 style="margin-top:6px">Copytrading y aprendizaje</h2>
      <div class="row">
        <label>Copytrading<select name="copytrading"><option value="1">Sí</option><option value="0">No</option></select></label>
        <label>Mín. ops observadas<input name="copy_min_ops" type="number" min="1"></label>
        <label>Mín. acierto trader (0-1)<input name="copy_min_wr" type="number" step="0.01" min="0" max="1"></label>
      </div>
      <div class="row">
        <label>Mercados escuchados<input name="copy_mercados" type="number" min="1" max="40"></label>
        <label>Furia mínima (0-3)<select name="furia_minima"><option value="3">3 · Furiosa siempre (solo señales fuertes)</option><option value="2">2 · Muy enojada</option><option value="1">1 · Enojada</option><option value="0">0 · Calmada</option></select></label>
        <label>Araña adaptativa<select name="adaptativo"><option value="1">Sí (se enoja y aprende)</option><option value="0">No</option></select></label>
      </div>
      <h2 style="margin-top:6px">Margen (forex / cripto / acciones)</h2>
      <div class="row">
        <label>Operar con margen<select name="operar_margen"><option value="1">Sí</option><option value="0">No</option></select></label>
        <label>Apalancamiento<input name="apalancamiento" type="number" min="1"></label>
      </div>
      <div class="row">
        <label>Stop loss %<input name="margen_sl" type="number" min="1" max="100"></label>
        <label>Take profit %<input name="margen_tp" type="number" min="1"></label>
        <label>Cierre tras (min)<input name="margen_minutos" type="number" min="1"></label>
      </div>
      <button class="btn primary" type="submit">Guardar configuración</button>
      <p id="cfg-msg" class="msg"></p>
    </form>
    <div class="card scroll">
      <h2>Mercados ganadores (backtest)</h2>
      <p class="muted small">Se analizan TODOS los mercados disponibles: 6 estrategias en ~1000 velas reales de cada uno. Se elige con el 70% de las velas, se valida con el 30% restante y se descarta todo resultado que pueda ser suerte. Se repite cada 20 min.</p>
      <h2 style="margin:4px 0 6px">🔬 Estudio de tu script PRO SIGNAL</h2>
      <p class="muted small">Mide tu script con velas reales de 1, 2 y 5 minutos, con vencimiento de 1 a 5 velas, entrando solo en la flecha (cruce) o en cada vela a favor mientras dure la tendencia.</p>
      <button id="btn-est" class="btn ghost sm" type="button">🔬 Estudiar mi script</button> <span id="est-st" class="muted small-txt"></span>
      <table class="rank" style="margin:8px 0 14px"><thead><tr><th>Velas</th><th>Entrada</th><th>Vence en</th><th>Acierto</th><th>Operaciones</th></tr></thead><tbody id="est-list"></tbody></table>
      <button id="btn-bt" class="btn ghost sm" type="button">🧪 Correr backtest ahora</button>
      <div id="pro-stats" class="pro-stats muted">Tu script PRO SIGNAL: se mide en el próximo backtest.</div>
      <table class="rank" style="margin-top:10px"><thead><tr><th>Mercado</th><th>Estrategia</th><th>Señales val.</th><th>Acierto val.</th><th>Valor esperado</th><th>Prob. suerte</th></tr></thead><tbody id="bt-list"></tbody></table>
      <div id="abiertas" class="hidden"></div><div id="senal" class="hidden"></div>
    </div>
  </section>

  <section class="pane" id="pane-learn">
    <div class="card scroll">
      <h2>📈 Estrategias en vivo</h2>
      <p class="muted small">Resultados reales de cada estrategia. Si una acierta menos de 50% en sus últimas 12+ operaciones, la araña la suspende 30 min y usa otra.</p>
      <table class="rank"><thead><tr><th>Estrategia</th><th>Operaciones</th><th>Acierto</th><th>G/P</th><th>Estado</th></tr></thead><tbody id="estr-list"></tbody></table>
      <h2 style="margin-top:14px">🧠 Lo que aprendió la araña</h2>
      <div id="learn" class="learn muted">Aún nada. Aprende de cada pérdida.</div>
    </div>
    <div class="card scroll copy">
      <h2>👥 Sentimiento de la multitud <span class="muted" id="cp-stats"></span></h2>
      <p class="muted small">IQ Option no envía las operaciones de otros traders a esta conexión, así que el copytrading está inactivo. Esto es el % de traders que compran en cada mercado.</p>
      <table class="rank hidden"><tbody id="cp-rank"></tbody></table>
      <div id="cp-mood" class="mood"></div>
      <div id="cp-feed" class="feed hidden"></div>
    </div>
  </section>
</main>

<section id="view-off" class="center hidden">
  <div class="card login">
    <h1>Motor apagado</h1>
    <p>Haz doble clic en <code>iniciar_bot.bat</code> dentro de la carpeta del proyecto y deja esa ventana abierta.</p>
    <p class="muted">Esta página se actualizará sola.</p>
  </div>
</section>

<script src="assets/app.js"></script>
<script src="assets/ops.js"></script>
<script src="assets/swarm.js"></script>
<script src="assets/hacker.js"></script>
<script>
  const tgb = document.getElementById('tg-swarm'), saved = localStorage.getItem('swarm-on');
  const swOn = saved === null ? true : saved === '1';
  document.body.classList.toggle('swarm-on', swOn); tgb.classList.toggle('on', swOn);
  tgb.onclick = () => { const v = !document.body.classList.contains('swarm-on'); document.body.classList.toggle('swarm-on', v); tgb.classList.toggle('on', v); localStorage.setItem('swarm-on', v ? '1' : '0'); };
  document.querySelectorAll('.tab').forEach(t => t.onclick = () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.toggle('on', x === t));
    document.querySelectorAll('.pane').forEach(p => p.classList.toggle('on', p.id === 'pane-' + t.dataset.tab));
  });
  document.getElementById('btn-bt').onclick = async () => { await api('backtest', {}); };
  document.getElementById('btn-est').onclick = async () => { await api('estudio', {}); };
</script>
</body>
</html>
