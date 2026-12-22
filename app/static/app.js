const $ = id => document.getElementById(id);
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const api = async (path, options) => {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error('Request failed (' + response.status + ')');
  return response.status === 204 ? null : response.json();
};
const json = body => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
const ms = n => n == null ? '—' : n.toLocaleString() + ' ms';
let selected = null;
function button(label, fn) {
  const b = el('button', label, 'secondary mini');
  b.onclick = async () => { try { await fn(); } catch (e) { alert(e.message); } };
  return b;
}
function render(data) {
  const msList = data.monitors;
  const count = msList.reduce((a,m) => a + m.count, 0);
  const good = msList.reduce((a,m) => a + m.successes, 0);
  const cards = [['Monitors', msList.length], ['Healthy', msList.filter(m => m.enabled && m.state === 'healthy').length],
    ['In alert', msList.filter(m => m.enabled && m.state === 'alert').length],
    ['Success rate', count ? (100 * good / count).toFixed(1) + '%' : '—']];
  $('summary').replaceChildren(...cards.map(([label,value]) => {
    const card = el('div', undefined, 'card');
    card.append(el('p', label, 'muted'), el('strong', value)); return card;
  }));
  const rows = msList.map(m => {
    const row = el('div', undefined, 'row');
    const identity = el('div', undefined, 'identity');
    identity.append(el('div', m.name, 'name'), el('div', m.url, 'url'));
    const state = m.enabled ? m.state : 'paused';
    const badge = el('span', state, 'badge ' + state);
    const wrap = el('div'); wrap.append(badge);
    row.append(identity, wrap);
    for (const key of ['p50','p95','p99']) {
      const metric = el('div', undefined, 'metric');
      metric.append(el('small', key.toUpperCase()), el('span', ms(m[key]))); row.append(metric);
    }
    const actions = el('div', undefined, 'row-actions');
    actions.append(button('View', async () => {selected = m.id; await detail(m.id, m.name);}),
      button(m.enabled ? 'Pause' : 'Resume', async () => {
        await api('/api/monitors/' + m.id, {...json({enabled:!m.enabled}), method:'PATCH'}); await refresh();
      }));
    row.append(actions); return row;
  });
  $('monitors').replaceChildren(...(rows.length ? rows : [el('p','No monitors yet. Add an endpoint to begin.','empty')]));
}
async function detail(id, name) {
  const checks = await api('/api/monitors/' + id + '/checks?limit=60');
  if (selected !== id) return;
  $('detail').hidden = false;
  $('detail-title').textContent = name + ' · recent checks';
  const values = checks.slice().reverse().map(c => c.latency_ms);
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox','0 0 600 160');
  svg.setAttribute('role','img'); svg.setAttribute('aria-label','Recent latency trend');
  const line = document.createElementNS(ns, 'polyline');
  const max = Math.max(1, ...values);
  line.setAttribute('points', values.map((v,i) => (12 + i * 576 / Math.max(1, values.length-1)) + ',' + (148 - v / max * 136)).join(' '));
  line.setAttribute('fill','none'); line.setAttribute('stroke','#72e1c2'); line.setAttribute('stroke-width','3');
  svg.append(line); $('chart').replaceChildren(svg);
  $('history').replaceChildren(...checks.slice(0,8).map(c =>
    el('div', new Date(c.checked_at).toLocaleString() + ' · ' + (c.success ? 'OK' : 'Failed') +
      ' · ' + ms(c.latency_ms) + ' · ' + c.attempts + ' attempt(s)', 'history-row')));
}
async function refresh() {
  try {
    const [data, alerts] = await Promise.all([api('/api/dashboard'), api('/api/alerts?limit=10')]);
    render(data);
    $('alerts').replaceChildren(...(alerts.length ? alerts.map(a => {
      const row = el('div', undefined, 'alert-row');
      row.append(el('span', a.kind, 'badge ' + a.kind), el('span', a.message),
        el('time', new Date(a.created_at).toLocaleString())); return row;
    }) : [el('p','No alerts recorded.','empty')]));
    $('connection').textContent = '● Live'; $('connection').className = 'connection live';
  } catch (e) {
    $('connection').textContent = 'Offline'; $('connection').className = 'connection';
  }
}
$('add').onclick = () => { $('form-error').textContent = ''; $('dialog').showModal(); };
$('cancel').onclick = () => $('dialog').close();
$('close-detail').onclick = () => {selected = null; $('detail').hidden = true;};
$('form').onsubmit = async event => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(event.target));
  for (const key of ['interval_seconds','latency_threshold_ms','failure_threshold','retries']) body[key] = Number(body[key]);
  try {
    await api('/api/monitors', json(body)); event.target.reset(); $('dialog').close(); await refresh();
  } catch (e) { $('form-error').textContent = e.message; }
};
refresh();
setInterval(refresh, 5000);
