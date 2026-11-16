// The garage: one square per parking space. Red = a car is standing in it, green = free.
// The squares follow the sensors by themselves (the screen reloads every few seconds).
import { DEL, GET, POST, PUT } from '../core/api.js';
import { $, check as checkbox, esc, field, guarded, modal, on, selectField, table, toast } from '../core/ui.js';

const tile = (label, id, tone, value, sub) => `<div class="card tile"><div class="tile-label">${label}</div><div class="tile-value ${tone}" id="${id}">${value}</div><div class="tile-sub">${esc(sub)}</div></div>`;

const KINDS = [['standard', 'Standard'], ['accessible', 'Accessible'], ['electric', 'Electric charging'], ['reserved', 'Reserved']];
const KIND_MARK = { accessible: '♿', electric: '⚡', reserved: 'R' };
const kindLabel = (k) => (KINDS.find(([v]) => v === k) || ['', ''])[1];

function since(stamp) {
  if (!stamp) return '';
  const mins = Math.max(0, Math.round((Date.now() - new Date(stamp.replace(' ', 'T'))) / 60000));
  if (mins < 60) return `${mins} min`;
  const h = Math.floor(mins / 60);
  return h < 48 ? `${h} h ${mins % 60} min` : `${Math.floor(h / 24)} d`;
}

export async function garageView(el, { ctx, alive }) {
  const g = await GET('/parking');
  if (!alive()) return;
  const mark = ctx.can('parking.mark');
  const manage = ctx.can('parking.manage');
  const t = g.totals;
  const pct = t.total ? Math.round((t.occupied / t.total) * 100) : 0;
  const square = (s) => {
    const state = s.out_of_service ? 'closed' : s.occupied ? 'used' : 'free';
    const word = s.out_of_service ? 'Out of service' : s.occupied ? 'Occupied' : 'Free';
    const how = s.out_of_service ? '' : s.sensor_id ? 'Sensor' : 'By hand';
    return `<button type="button" class="space ${state}${s.silent ? ' silent' : ''}" data-space="${s.id}" data-state="${state}" ${mark && !s.out_of_service ? '' : 'disabled'}
      title="${esc(s.code)} — ${esc(kindLabel(s.kind))}">
      <span class="space-top"><b class="space-code">${esc(s.code)}</b>${KIND_MARK[s.kind] ? `<span class="space-kind" title="${esc(kindLabel(s.kind))}">${KIND_MARK[s.kind]}</span>` : ''}</span>
      <span class="space-state">${word}</span>
      <span class="space-note">${s.silent ? '⚠ <span>Sensor silent</span>' : s.occupied && !s.out_of_service ? (s.valet_plate ? `<span dir="ltr">${esc(s.valet_plate)}</span>` : `<span>${since(s.occupied_since)}</span>`) : `<span>${how}</span>`}</span></button>`;
  };
  el.innerHTML = `<div class="page-head"><div class="grow"><h1>Garage</h1>
      <div class="sub">Each square is one parking space. Red: a car is in it. Green: it is free.${mark ? ' Click a space to change it by hand.' : ''}</div></div>
      <div class="btn-row">${manage ? '<button class="btn" id="setup">Spaces & sensors…</button>' : ''}</div></div>
    <div class="tiles" id="garage-totals">
      ${tile('Parking spaces', 'p-total', '', t.total, t.out_of_service ? `${t.out_of_service} out of service` : '')}
      ${tile('Used', 'p-used', 'text-bad', t.occupied, `${pct}% full`)}
      ${tile('Free', 'p-free', 'text-good', t.free, t.total && !t.free ? 'The garage is full' : '')}
    </div>
    <div class="garage-bar" role="img" aria-label="${t.occupied} used, ${t.free} free"><span style="width:${pct}%"></span></div>
    <div class="legend"><span><i class="dot used"></i> <span>Occupied</span></span><span><i class="dot free"></i> <span>Free</span></span>
      <span><i class="dot closed"></i> <span>Out of service</span></span></div>
    ${g.levels.map((lv) => `<div class="card garage-level"><div class="card-head"><h2>${esc(lv.level || 'Garage')}</h2>
        <span class="small level-count" data-level="${esc(lv.level)}"><b class="text-bad">${lv.occupied} used</b> · <b class="text-good">${lv.free} free</b></span></div>
        <div class="card-body"><div class="space-grid">${g.spaces.filter((s) => s.level === lv.level).map(square).join('')}</div></div></div>`).join('')
      || `<div class="card card-body empty">No parking spaces yet.${manage ? ' Add them under “Spaces & sensors…”.' : ''}</div>`}`;
  on(el, '.space', 'click', async (e, b) => {
    const s = g.spaces.find((x) => x.id === +b.dataset.space);
    const ok = await guarded(() => POST(`/parking/spaces/${s.id}/occupancy`, { occupied: !s.occupied }), `${s.code}: ${s.occupied ? 'free' : 'occupied'}`);
    if (ok) ctx.refresh();
  });
  if ($('#setup', el)) $('#setup', el).addEventListener('click', async () => { await setupDialog(g.sensor_key_set); ctx.refresh(); });
}

async function setupDialog(keySet) {
  await modal({ title: 'Parking spaces and sensors', wide: true, cancel: 'Done',
    body: `<div id="spaces-list" class="scroll-box"></div>
      <h3 class="section-title">Add spaces</h3>
      <div class="row-form">${field('Prefix', 'prefix', '', 'placeholder="B2-" maxlength="10"')}${field('First number', 'first', 1, 'type="number" min="0"')}
        ${field('How many', 'count', 10, 'type="number" min="1" max="500"')}${field('Level', 'level', '', 'placeholder="Basement 2" maxlength="30"')}
        ${selectField('Type', 'kind', KINDS, 'standard')}${field('Sensor prefix (optional)', 'sensor_prefix', '', 'placeholder="sensor-b2-" maxlength="40"')}
        <button type="button" class="btn primary" id="add-spaces">Add spaces</button></div>
      <h3 class="section-title">Sensors</h3>
      <p class="small">Each sensor (or the camera system) tells the hotel when a car arrives or leaves by sending its sensor name and <code>occupied</code> true or false,
        with the garage’s key in the <code>X-Sensor-Key</code> header:</p>
      <pre class="code-box" dir="ltr">POST ${esc(location.origin)}/api/parking/sensor
X-Sensor-Key: (the key)
{"readings": [{"sensor_id": "sensor-b1-01", "occupied": true}, {"sensor_id": "sensor-b1-02", "occupied": false}]}</pre>
      <div class="btn-row"><button type="button" class="btn" id="new-key">${keySet ? 'Replace the sensor key' : 'Create the sensor key'}</button>
        <span class="small muted" id="key-state">${keySet ? 'A key is in use. Replacing it stops the old one at once.' : 'No key yet: sensors cannot report.'}</span></div>
      <div id="key-box" class="hidden"><div class="secret" id="sensor-key" dir="ltr"></div><p class="small muted">Copy it now — it will not be shown again.</p></div>`,
    onOpen: (m) => {
      const list = $('#spaces-list', m);
      const draw = async () => {
        const { spaces } = await GET('/parking');
        list.innerHTML = table(['Space', 'Level', 'Type', 'Sensor', 'Last heard', 'Out of service', ''], spaces.map((s) => `<tr data-row="${s.id}">
          <td><b>${esc(s.code)}</b></td><td>${esc(s.level)}</td><td>${esc(kindLabel(s.kind))}</td>
          <td><input class="mini" data-sensor="${s.id}" value="${esc(s.sensor_id || '')}" placeholder="—" aria-label="Sensor" maxlength="60"></td>
          <td class="small">${s.sensor_id ? (s.last_seen_at ? `<span>${since(s.last_seen_at)}</span>` : 'Never') : ''}</td>
          <td>${checkbox('', 'oos', s.out_of_service).replace('<input', `<input data-oos="${s.id}"`)}</td>
          <td class="actions"><button type="button" class="btn sm ghost danger" data-del-space="${s.id}" title="Delete space" aria-label="Delete space">✕</button></td></tr>`).join(''), 'No parking spaces yet');
        const save = async (id, change) => {
          const s = spaces.find((x) => x.id === id);
          await guarded(() => PUT('/parking/spaces/' + id, { code: s.code, level: s.level, kind: s.kind, sensor_id: s.sensor_id || '', out_of_service: !!s.out_of_service, ...change }), 'Saved');
          draw();
        };
        on(list, '[data-sensor]', 'change', (e, i) => save(+i.dataset.sensor, { sensor_id: i.value.trim() }));
        on(list, '[data-oos]', 'change', (e, box) => save(+box.dataset.oos, { out_of_service: box.checked }));
        on(list, '[data-del-space]', 'click', async (e, b) => { if (await guarded(() => DEL('/parking/spaces/' + b.dataset.delSpace), 'Space deleted')) draw(); });
      };
      $('#add-spaces', m).addEventListener('click', async () => {
        const f = $('form', m);
        const body = { prefix: f.prefix.value, first: f.first.value, count: f.count.value, level: f.level.value, kind: f.kind.value, sensor_prefix: f.sensor_prefix.value };
        if (await guarded(() => POST('/parking/spaces/bulk', body), 'Spaces added')) draw();
      });
      $('#new-key', m).addEventListener('click', async () => {
        try {
          const { key } = await POST('/parking/sensor-key');
          $('#key-state', m).textContent = 'A key is in use. Replacing it stops the old one at once.';
          $('#new-key', m).textContent = 'Replace the sensor key';
          $('#sensor-key', m).textContent = key;
          $('#key-box', m).classList.remove('hidden');
        } catch (err) { toast(err.message, 'error'); }
      });
      draw();
    } });
}
