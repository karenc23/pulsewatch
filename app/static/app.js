const $ = id => document.getElementById(id);
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const ns = 'http://www.w3.org/2000/svg';
function svg(tag, attrs = {}) {
  const node = document.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}
function icon(name) {
  const node = svg('svg', {class:'icon', 'aria-hidden':'true'});
  node.append(svg('use', {href:'#i-' + name}));
  return node;
}
async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error('Request failed (' + response.status + ')');
  return response.status === 204 ? null : response.json();
}
const json = body => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
const ms = n => n == null ? '—' : Number(n).toLocaleString(undefined, {maximumFractionDigits:1}) + ' ms';
const number = n => Number(n || 0).toLocaleString();
const time = value => new Date(value).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
const date = value => new Date(value).toLocaleString([], {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'});
const colors = {};
function updateChartColors() {
  const style = getComputedStyle(document.documentElement);
  for (const key of ['p50','p95','p99']) colors[key] = style.getPropertyValue('--chart-' + key).trim();
}
updateChartColors();
const pages = {
  overview:['Overview','WORKSPACE OVERVIEW','Live health and performance across your endpoints.'],
  monitors:['Monitors','ENDPOINT INVENTORY','Inspect endpoint health, recent checks and response times.'],
  alerts:['Alerts','INCIDENT HISTORY','Review firing, recovery and security events.'],
  security:['Security','SECURITY MONITORING','Track repeated failed logins from your sample application.'],
  benchmark:['Benchmark','PERFORMANCE EVIDENCE','Review the measured local load test and its conditions.']
};
let view = 'overview', windowSize = '1h', data = null, events = [], securityEvents = [];
let benchmark = null, selected = null, revision = 0, activeSeries = new Set(['p50','p95','p99']);

function empty(message) { return el('p', message, 'empty'); }
function action(label, fn, cls = 'secondary') {
  const b = el('button', label, cls);
  b.type = 'button';
  b.onclick = async () => {
    try { await fn(); } catch (e) { showError(e.message); }
  };
  return b;
}
function showError(message) {
  $('error-banner').hidden = false;
  $('error-banner').textContent = message;
}
function navigate() {
  const next = location.hash.slice(1);
  view = Object.hasOwn(pages, next) ? next : 'overview';
  const [title, eyebrow, subtitle] = pages[view];
  $('page-title').textContent = title;
  $('crumb').textContent = title;
  $('eyebrow').textContent = eyebrow;
  $('page-subtitle').textContent = subtitle;
  $('range-control').hidden = !['overview','monitors','security'].includes(view);
  document.querySelectorAll('.view').forEach(n => n.hidden = n.id !== 'view-' + view);
  document.querySelectorAll('.nav-link').forEach(n => {
    n.classList.toggle('active', n.dataset.view === view);
    if (n.dataset.view === view) n.setAttribute('aria-current','page');
    else n.removeAttribute('aria-current');
  });
  if (data && data.window === windowSize) render();
  refresh();
}
function kpi(label, value, caption, glyph, tone) {
  const card = el('article', null, 'kpi');
  const top = el('div', null, 'kpi-top');
  const mark = el('span', null, 'kpi-icon ' + tone); mark.append(icon(glyph));
  top.append(el('span', label, 'kpi-label'), mark);
  card.append(top, el('strong', value, 'kpi-value'), el('span', caption, 'kpi-caption'));
  return card;
}
function renderKpis() {
  const monitors = data.monitors;
  const enabled = monitors.filter(m => m.enabled);
  const healthy = enabled.filter(m => m.state === 'healthy').length;
  const firing = enabled.filter(m => m.state === 'alert').length;
  const s = data.summary;
  $('kpis').replaceChildren(
    kpi('Active monitors', number(enabled.length), number(monitors.length - enabled.length) + ' paused', 'server','blue'),
    kpi('Healthy', number(healthy), 'Currently healthy', 'check','mint'),
    kpi('In alert', number(firing), 'Requires attention', 'alert', firing ? 'rose' : 'muted'),
    kpi('P95 latency', ms(s.p95), 'Across selected range', 'clock','violet')
  );
}
function niceMax(value) {
  const magnitude = Math.pow(10, Math.floor(Math.log10(Math.max(1, value))));
  return Math.ceil(Math.max(1, value) / magnitude * 2) / 2 * magnitude;
}
function latencyChart(container, points, step, hours, keys = [...activeSeries]) {
  container.replaceChildren();
  if (!points.length) { container.append(empty('No checks in this time range yet.')); return; }
  const W = Math.max(250, Math.round(container.clientWidth || 720));
  const H = Math.max(170, Math.round(container.clientHeight || 205));
  const L = 55, R = 16, T = 12, B = 29;
  const end = Date.now();
  const start = Math.max(end - hours * 3600000, new Date(points[0].at).getTime() - step * 1000);
  const axisTime = stamp => new Date(stamp).toLocaleTimeString([], end - start < 600000
    ? {hour:'2-digit', minute:'2-digit', second:'2-digit'} : {hour:'2-digit', minute:'2-digit'});
  const max = niceMax(Math.max(1, ...points.flatMap(p => keys.map(k => p[k] || 0))) * 1.08);
  const x = t => L + Math.max(0, Math.min(1, (t - start) / (end - start))) * (W - L - R);
  const y = v => H - B - v / max * (H - T - B);
  const chart = svg('svg', {viewBox:'0 0 ' + W + ' ' + H, role:'img',
    'aria-label':'Response time percentiles over the selected time range', preserveAspectRatio:'none'});
  const defs = svg('defs'), gradient = svg('linearGradient', {id:'latency-fill', x1:'0', y1:'0', x2:'0', y2:'1'});
  gradient.append(svg('stop', {offset:'0%', 'stop-color':colors.p95, 'stop-opacity':'.20'}),
    svg('stop', {offset:'100%', 'stop-color':colors.p95, 'stop-opacity':'.015'}));
  defs.append(gradient); chart.append(defs);
  for (let i = 0; i <= 4; i++) {
    const v = max * i / 4, yy = y(v);
    chart.append(svg('line', {x1:L, x2:W-R, y1:yy, y2:yy, class:'grid-line'}));
    const label = svg('text', {x:L-9, y:yy+4, 'text-anchor':'end', class:'axis-label'});
    label.textContent = Number(v.toFixed(1)).toLocaleString() + ' ms'; chart.append(label);
  }
  const ticks = W < 480 ? 2 : 4;
  for (let i = 0; i <= ticks; i++) {
    const xx = L + i / ticks * (W-L-R);
    const label = svg('text', {x:xx, y:H-6, 'text-anchor':i===0?'start':i===ticks?'end':'middle', class:'axis-label'});
    label.textContent = axisTime(start + (end-start)*i/ticks); chart.append(label);
  }
  for (const key of keys) {
    let segment = [], previous = null;
    const flush = () => {
      if (key === 'p95' && segment.length > 1) {
        const firstX = segment[0].split(',')[0], lastX = segment[segment.length-1].split(',')[0];
        chart.append(svg('polygon', {points:firstX + ',' + (H-B) + ' ' + segment.join(' ') + ' ' +
          lastX + ',' + (H-B), fill:'url(#latency-fill)'}));
      }
      if (segment.length > 1) chart.append(svg('polyline', {points:segment.join(' '), fill:'none',
        stroke:colors[key], 'stroke-width':2.5, 'stroke-linejoin':'round', 'stroke-linecap':'round',
        'vector-effect':'non-scaling-stroke'}));
      else if (segment.length === 1) {
        const [cx,cy] = segment[0].split(',');
        chart.append(svg('circle', {cx,cy,r:3,fill:colors[key]}));
      }
      segment = [];
    };
    for (const p of points) {
      const stamp = new Date(p.at).getTime();
      if (previous !== null && stamp - previous > step * 1500) flush();
      segment.push(x(stamp) + ',' + y(p[key])); previous = stamp;
    }
    flush();
  }
  const cross = svg('line', {y1:T,y2:H-B,class:'crosshair',visibility:'hidden'});
  chart.append(cross);
  const tooltip = el('div', null, 'chart-tooltip'); tooltip.hidden = true;
  chart.addEventListener('pointermove', event => {
    const rect = chart.getBoundingClientRect();
    const xx = (event.clientX-rect.left) / rect.width * W;
    const nearest = points.reduce((a,b) => Math.abs(x(new Date(a.at).getTime())-xx) < Math.abs(x(new Date(b.at).getTime())-xx) ? a : b);
    const px = x(new Date(nearest.at).getTime());
    cross.setAttribute('x1',px); cross.setAttribute('x2',px); cross.setAttribute('visibility','visible');
    tooltip.textContent = axisTime(new Date(nearest.at).getTime()) + ' · ' + keys.map(k => k.toUpperCase() + ' ' + ms(nearest[k])).join(' · ');
    tooltip.style.left = Math.max(0, Math.min(rect.width - 215, event.clientX - rect.left + 10)) + 'px';
    tooltip.hidden = false;
  });
  chart.addEventListener('pointerleave', () => { cross.setAttribute('visibility','hidden'); tooltip.hidden = true; });
  container.append(chart, tooltip);
}
function renderLegend() {
  $('chart-legend').replaceChildren(...Object.keys(colors).map(key => {
    const b = action(key.toUpperCase(), () => {
      if (activeSeries.has(key) && activeSeries.size > 1) activeSeries.delete(key);
      else activeSeries.add(key);
      renderChart();
    }, 'legend-item');
    b.style.setProperty('--series', colors[key]);
    b.setAttribute('aria-pressed', String(activeSeries.has(key)));
    return b;
  }));
}
function renderChart() {
  renderLegend();
  latencyChart($('latency-chart'), data.series, data.step_seconds, parseInt(windowSize));
}
function sparkline(samples) {
  const graph = svg('svg', {viewBox:'0 0 110 32', class:'spark', role:'img', 'aria-label':'Recent latency trend'});
  if (!samples.length) return graph;
  const max = Math.max(1, ...samples.map(s => s.latency_ms));
  const points = samples.map((s,i) => (3 + i*104/Math.max(1,samples.length-1)) + ',' + (29-s.latency_ms/max*25)).join(' ');
  graph.append(svg('polyline', {points, fill:'none', stroke:'var(--chart-spark)', 'stroke-width':2,
    'stroke-linecap':'round','stroke-linejoin':'round'}));
  return graph;
}
function monitorTable(target, monitors) {
  if (!monitors.length) { $(target).replaceChildren(empty('No matching monitors.')); return; }
  const table = el('div', null, 'monitor-table');
  const head = el('div', null, 'table-row table-head');
  for (const title of ['Endpoint','Status','Recent uptime','P95','Latency trend','']) head.append(el('span',title));
  table.append(head);
  for (const m of monitors) {
    const row = el('div', null, 'table-row');
    const identity = el('div', null, 'endpoint');
    identity.append(action(m.name, () => openDetail(m), 'name-button'), el('small',m.url,'endpoint-url'));
    const status = m.enabled ? m.state : 'paused';
    const badge = el('span', status, 'status ' + status);
    const uptime = el('div', null, 'uptime');
    if (!m.samples.length) uptime.append(el('small','No checks','caption'));
    else {
      const bars = el('div', null, 'uptime-bars');
      for (const sample of m.samples) {
        const bar = el('i',null,sample.success?'up':'down');
        bar.title = date(sample.at) + ' · ' + (sample.success?'Success':'Failed') + ' · ' + ms(sample.latency_ms);
        bars.append(bar);
      }
      uptime.append(bars, el('small', m.samples.filter(s=>s.success).length + '/' + m.samples.length + ' successful','caption'));
    }
    row.append(identity, badge, uptime, el('span',ms(m.p95),'table-metric'), sparkline(m.samples),
      action('View', () => openDetail(m), 'small-button'));
    table.append(row);
  }
  $(target).replaceChildren(table);
}
function incident(a) {
  const item = el('article', null, 'incident');
  const glyph = el('span', null, 'incident-icon ' + a.kind);
  glyph.append(icon(a.kind === 'security' ? 'shield' : a.kind === 'recovery' ? 'check' : 'alert'));
  const body = el('div', null, 'incident-body');
  const label = a.kind === 'security' ? 'Security' : a.kind === 'recovery' ? 'Recovery' : 'Firing';
  const state = a.kind === 'firing' ? (a.resolved_at ? 'Recovered' : !a.monitor_enabled ? 'Paused' :
    a.monitor_state === 'alert' ? 'Open' : 'No recovery') : a.kind === 'security' ? 'Detected' : 'Resolved';
  const meta = el('div', null, 'incident-meta');
  const severity = a.kind === 'recovery' ? 'Info' : 'High';
  meta.append(el('span',label,'pill ' + a.kind), el('span',severity + ' severity','severity'),
    el('span',state,'incident-state'), el('time',date(a.created_at)));
  body.append(el('strong',a.message), meta);
  item.append(glyph, body);
  return item;
}
function incidents(target, list) {
  $(target).replaceChildren(...(list.length ? list.map(incident) : [empty('No alerts recorded.')] ));
}
function renderMonitors() {
  const query = $('search').value.trim().toLowerCase(), status = $('status-filter').value;
  const list = data.monitors.filter(m => (m.name + ' ' + m.url).toLowerCase().includes(query) &&
    (status === 'all' || (m.enabled ? m.state : 'paused') === status));
  monitorTable('all-monitors', list);
}
function render() {
  if (!data) return;
  const count = new Set(events.filter(a => a.kind === 'firing' && !a.resolved_at &&
    a.monitor_enabled && a.monitor_state === 'alert').map(a => a.monitor_id)).size;
  $('nav-count').hidden = !count; $('nav-count').textContent = count;
  if (view === 'overview') {
    renderKpis(); renderChart();
    incidents('recent-alerts', events.slice(0,4));
    monitorTable('overview-monitors', data.monitors.slice(0,5));
  } else if (view === 'monitors') renderMonitors();
  else if (view === 'alerts') {
    const filter = $('alert-filter').value;
    incidents('all-alerts', filter === 'security' ? securityEvents : events.filter(a => filter === 'all' || a.kind === filter));
  } else if (view === 'security') {
    $('security-kpis').replaceChildren(
      kpi('Failed logins', number(data.security.failures), 'In selected range', 'shield','rose'),
      kpi('Distinct sources', number(data.security.sources), 'Hashed source identifiers', 'server','blue'),
      kpi('Recent detections', number(securityEvents.length), 'Latest 100 alerts', 'bell','violet'));
    incidents('security-alerts', securityEvents);
  } else if (view === 'benchmark' && benchmark) renderBenchmark();
}
function renderBenchmark() {
  const b = benchmark, c = b.benchmark_context;
  const wrap = el('div');
  const cards = el('div', null, 'kpis');
  cards.append(kpi('Throughput',number(Math.round(b.requests_per_second)) + ' req/s','Five minute run','gauge','blue'),
    kpi('P95 latency',b.latency_ms.p95.toFixed(2) + ' ms','95% of requests within this time','clock','violet'),
    kpi('Requests',number(b.requests),'20 concurrent clients','chart','mint'),
    kpi('Failures',number(b.failures),'HTTP request failures','check','mint'));
  const panel = el('section', null, 'panel');
  const heading = el('div',null,'panel-heading');
  const title = el('div'); title.append(el('p','SUSTAINED RUN','eyebrow'),el('h2','Throughput over time'),
    el('p','Requests per second in 30 second windows','caption')); heading.append(title); panel.append(heading);
  const bars = el('div',null,'benchmark-bars');
  const windows = b.windows_30_seconds.filter(w => w.start_second < b.requested_duration_seconds);
  const max = Math.max(1,...windows.map(w=>w.requests/30));
  for (const w of windows) {
    const col = el('div',null,'bar-column'), bar = el('div',null,'bench-bar');
    bar.style.height = (w.requests/30/max*100) + '%';
    bar.title = (w.requests/30).toFixed(1) + ' req/s';
    bar.setAttribute('role','img'); bar.setAttribute('aria-label',bar.title);
    col.append(bar,el('small',Math.floor(w.start_second/60) + ':' + String(w.start_second%60).padStart(2,'0'))); bars.append(col);
  }
  panel.append(bars);
  const context = el('section',null,'panel');
  context.append(el('p','METHODOLOGY','eyebrow'),el('h2','Run conditions'));
  const dl = el('dl',null,'context-list');
  for (const [label,value] of [['Route','GET /api/dashboard'],['Monitors',c.mock_monitors + ' mock endpoints'],
      ['Check interval',c.configured_check_interval_seconds + ' seconds'],['Host',c.host_cpu + ' · ' + c.host_memory_gib + ' GiB RAM'],
      ['Environment',c.host_os + ' · Docker ' + c.docker_engine],['Cache','Redis aggregate, 4 second TTL'],
      ['Generator',c.load_generator],['Recorded',date(b.timestamp_utc)]]) {
    const row = el('div'); row.append(el('dt',label),el('dd',value)); dl.append(row);
  }
  context.append(dl,el('p','This is a local benchmark of the cached dashboard route. It does not measure production capacity.','caption'));
  wrap.append(cards,panel,context); $('benchmark-content').replaceChildren(wrap);
}
async function openDetail(m) {
  selected = m;
  $('detail-title').textContent = m.name; $('detail-url').textContent = m.url;
  $('detail-chart').replaceChildren(empty('Loading recent checks…')); $('history').replaceChildren();
  $('detail-dialog').showModal();
  const checks = await api('/api/monitors/' + m.id + '/checks?limit=60');
  if (!selected || selected.id !== m.id) return;
  const points = checks.slice().reverse();
  const chart = el('div',null,'detail-trend');
  chart.append(sparkline(points),el('span','Last ' + points.length + ' checks','caption'));
  $('detail-chart').replaceChildren(chart);
  $('history').replaceChildren(...(checks.length ? checks.slice(0,10).map(c => {
    const row = el('div',null,'history-row');
    row.append(el('span',date(c.checked_at)),el('span',c.success?'Success':'Failed',c.success?'good-text':'bad-text'),
      el('span',ms(c.latency_ms)),el('span',c.attempts + ' attempt(s)')); return row;
  }) : [empty('No checks recorded yet.')]));
  $('detail-actions').replaceChildren(action(m.enabled?'Pause monitor':'Resume monitor', async () => {
    await api('/api/monitors/' + m.id, {...json({enabled:!m.enabled}), method:'PATCH'});
    $('detail-dialog').close(); await refresh();
  }));
}
async function refresh() {
  const token = ++revision, range = windowSize;
  try {
    const [insight, alerts, security] = await Promise.all([
      api('/api/insights?window=' + range), api('/api/alerts?limit=200'),
      api('/api/alerts?kind=security&limit=100')
    ]);
    if (token !== revision) return;
    data = insight; events = alerts; securityEvents = security;
    if (view === 'benchmark' && !benchmark) benchmark = await api('/api/benchmark');
    if (token !== revision) return;
    render();
    $('connection').className = 'connection live'; $('connection').replaceChildren(el('i'),document.createTextNode('Live'));
    $('updated').textContent = 'Updated ' + time(Date.now()) + ' · refreshes every 15s';
    $('error-banner').hidden = true;
  } catch (e) {
    if (token !== revision) return;
    $('connection').className = 'connection offline'; $('connection').replaceChildren(el('i'),document.createTextNode('Offline'));
    showError('Could not refresh workspace data. ' + e.message);
  }
}
document.querySelectorAll('[data-view]').forEach(n => n.onclick = () => { location.hash = n.dataset.view; });
document.querySelectorAll('[data-go]').forEach(n => n.onclick = () => { location.hash = n.dataset.go; });
$('range').onchange = () => { windowSize = $('range').value; refresh(); };
$('search').oninput = () => { if (data) renderMonitors(); };
$('status-filter').onchange = () => { if (data) renderMonitors(); };
$('alert-filter').onchange = render;
$('add').onclick = () => { $('form-error').textContent = ''; $('dialog').showModal(); };
$('cancel').onclick = () => $('dialog').close();
$('close-detail').onclick = () => $('detail-dialog').close();
$('detail-dialog').onclose = () => { selected = null; };
$('form').onsubmit = async event => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(event.target));
  for (const key of ['interval_seconds','latency_threshold_ms','failure_threshold','retries']) body[key] = Number(body[key]);
  try {
    await api('/api/monitors', json(body)); event.target.reset(); $('dialog').close(); await refresh();
  } catch (e) { $('form-error').textContent = e.message; }
};
const themeMedia = matchMedia('(prefers-color-scheme: dark)');
function savedTheme() {
  try { return localStorage.getItem('pulsewatch-theme'); } catch (_) { return null; }
}
function applyTheme(theme, persist = false) {
  document.documentElement.dataset.theme = theme;
  const next = theme === 'dark' ? 'Light' : 'Dark';
  $('theme-label').textContent = next + ' mode';
  $('theme-toggle').setAttribute('aria-label', 'Switch to ' + next.toLowerCase() + ' mode');
  $('theme-toggle').title = 'Switch to ' + next.toLowerCase() + ' mode';
  $('theme-icon').setAttribute('href', theme === 'dark' ? '#i-sun' : '#i-moon');
  document.querySelector('meta[name="theme-color"]').content = theme === 'dark' ? '#17110e' : '#fff5ea';
  if (persist) {
    try { localStorage.setItem('pulsewatch-theme', theme); } catch (_) {}
  }
  updateChartColors();
  if (data && view === 'overview') renderChart();
}
$('theme-toggle').onclick = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true);
themeMedia.addEventListener('change', event => {
  if (!['dark','light'].includes(savedTheme())) applyTheme(event.matches ? 'dark' : 'light');
});
window.addEventListener('storage', event => {
  if (event.key === 'pulsewatch-theme' || event.key === null) {
    const theme = savedTheme();
    applyTheme(['dark','light'].includes(theme) ? theme : themeMedia.matches ? 'dark' : 'light');
  }
});
applyTheme(document.documentElement.dataset.theme);
window.addEventListener('hashchange',navigate);
let resizeTimer;
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { if (data && view === 'overview') renderChart(); }, 150);
});
navigate();
setInterval(refresh,15000);
