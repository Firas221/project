// Valet parking: the cars the hotel's drivers are looking after — to park, parked, and asked for.
import { GET, POST } from '../core/api.js';
import { $, badge, esc, field, fmtDateTime, guarded, modal, money, on, selectField, table, textField } from '../core/ui.js';

const tile = (label, id, tone, value) => `<div class="card tile"><div class="tile-label">${label}</div><div class="tile-value ${tone}" id="${id}">${value}</div></div>`;
const minutesSince = (stamp) => Math.max(0, Math.round((Date.now() - new Date(stamp.replace(' ', 'T'))) / 60000));
const SETTLED = { room: 'On the room bill', cash: 'Cash', card: 'Card', free: 'Free of charge' };

export async function valetView(el, { ctx, alive }) {
  const v = await GET('/valet');
  if (!alive()) return;
  const work = ctx.can('valet.work');
  const waive = ctx.can('parking.manage');
  const spaceOptions = v.free_spaces.map((s) => [s.id, `${s.code}${s.level ? ' · ' + s.level : ''}`]);
  const card = (t) => `<div class="valet-card ${t.status}" data-ticket="${t.id}">
      <div class="valet-plate" dir="ltr">${esc(t.plate)}</div>
      <div class="small">${esc(t.vehicle)}</div>
      <div><b>${esc(t.customer_name)}</b>${t.room_number ? ` · <span>Room ${esc(t.room_number)}</span>` : ''}</div>
      <div class="small muted">${esc(t.code)}${t.key_tag ? ` · <span>Key ${esc(t.key_tag)}</span>` : ''} · <span>${minutesSince(t.requested_at || t.received_at)} min</span></div>
      ${t.space_code ? `<div class="valet-space"><span>Space</span> <b dir="ltr">${esc(t.space_code)}</b>${t.space_level ? ` <span class="small">${esc(t.space_level)}</span>` : ''}</div>` : ''}
      ${t.status === 'requested' ? `<div class="small"><span>Asked for by</span> ${esc(t.requested_by)}</div>` : ''}
      ${t.notes ? `<div class="small muted">${esc(t.notes)}</div>` : ''}
      <div class="btn-row">${work && t.status !== 'requested' ? `<button class="btn sm ${t.status === 'received' ? 'primary' : ''}" data-park="${t.id}">${t.status === 'received' ? 'Park…' : 'Move…'}</button>` : ''}
        ${t.status !== 'requested' ? `<button class="btn sm" data-ask="${t.id}">Bring to the door</button>` : ''}
        ${work ? `<button class="btn sm ${t.status === 'requested' ? 'primary' : ''}" data-back="${t.id}">Hand back…</button>` : ''}</div></div>`;
  const column = (status, title, empty) => {
    const list = v.tickets.filter((t) => t.status === status);
    return `<div class="valet-col" data-col="${status}"><h2>${title} <span class="count">${list.length}</span></h2>${list.map(card).join('') || `<div class="empty small">${empty}</div>`}</div>`;
  };
  el.innerHTML = `<div class="page-head"><div class="grow"><h1>Valet</h1><div class="sub">Cars the hotel is looking after. The fee is ${money(v.fee.total)} per car, taxes included.</div></div>
      <div class="btn-row">${work ? '<button class="btn primary" id="receive">+ Receive a car</button>' : ''}<a class="btn" href="#/garage">Garage</a></div></div>
    <div class="tiles">${tile('Cars with us', 'v-with-us', '', v.counts.with_us)}${tile('Asked for', 'v-requested', v.counts.requested ? 'text-bad' : '', v.counts.requested)}
      ${tile('Free spaces', 'v-free', 'text-good', v.counts.free_spaces)}</div>
    <div class="valet-board">${column('requested', 'Bring to the door', 'No car has been asked for')}${column('received', 'To park', 'No car is waiting to be parked')}
      ${column('parked', 'Parked', 'No car is parked')}</div>
    <div class="card" style="margin-top:16px"><div class="card-head"><h2>Handed back today</h2></div>
      ${table(['Car', 'Guest', 'Returned', 'Fee', ['Total', 'num'], 'Receipt'], v.returned_today.map((t) => `<tr><td><b dir="ltr">${esc(t.plate)}</b> <span class="small muted">${esc(t.vehicle)}</span></td>
        <td>${esc(t.customer_name)}${t.room_number ? ` · <span>Room ${esc(t.room_number)}</span>` : ''}</td><td class="small">${fmtDateTime(t.returned_at)}</td>
        <td>${badge(t.settlement === 'free' ? 'closed' : 'done', SETTLED[t.settlement])}</td><td class="num">${t.settlement === 'room' ? money(t.subtotal) : money(t.total)}</td>
        <td class="small">${esc(t.receipt_number || '')}</td></tr>`).join(''), 'No car has been handed back today')}</div>`;

  const ticket = (id) => v.tickets.find((t) => t.id === +id);
  if ($('#receive', el)) $('#receive', el).addEventListener('click', async () => {
    const made = await modal({ title: 'Receive a car', submit: 'Open ticket',
      body: `<div class="form-grid">${field('Number plate *', 'plate', '', 'required maxlength="20" autocomplete="off"')}${field('Car (colour and make)', 'vehicle', '', 'maxlength="80" placeholder="White Toyota Corolla"')}
        ${selectField('Guest staying in room', 'reservation_id', [['', '— Not staying in the hotel —'], ...v.in_house.map((r) => [r.reservation_id, `${r.room_number} · ${r.guest_name}`])], '')}
        ${field('Driver’s name (if not staying)', 'customer_name', '', 'maxlength="120"')}${field('Phone', 'phone', '', 'maxlength="40"')}${field('Key tag', 'key_tag', '', 'maxlength="20"')}
        ${textField('Notes (scratches, things left in the car)', 'notes')}</div>`,
      onSubmit: (f) => POST('/valet/tickets', { ...f, reservation_id: f.reservation_id || null }) });
    if (made) ctx.refresh();
  });
  on(el, '[data-park]', 'click', async (e, b) => {
    const t = ticket(b.dataset.park);
    if (!spaceOptions.length) { await modal({ title: 'The garage is full', body: '<p>There is no free space. Free one in the garage screen first.</p>', submit: 'OK', onSubmit: async () => true }); return; }
    const ok = await modal({ title: `Park ${t.plate}`, submit: 'Parked here',
      body: selectField('Space', 'space_id', spaceOptions, spaceOptions[0][0]), onSubmit: (f) => POST(`/valet/tickets/${t.id}/park`, { space_id: f.space_id }) });
    if (ok) ctx.refresh();
  });
  on(el, '[data-ask]', 'click', async (e, b) => { if (await guarded(() => POST(`/valet/tickets/${b.dataset.ask}/request`), 'The valet has been told')) ctx.refresh(); });
  on(el, '[data-back]', 'click', async (e, b) => {
    const t = ticket(b.dataset.back);
    const free = v.fee.subtotal <= 0;
    const ways = [...(t.room_number ? [['room', `On the bill of room ${t.room_number} (${money(v.fee.subtotal)} + taxes)`]] : []),
      ['cash', `Cash — ${money(v.fee.total)}`], ['card', `Card — ${money(v.fee.total)}`], ...(waive ? [['free', 'Free of charge']] : [])];
    const done = await modal({ title: `Hand back ${t.plate}`, submit: 'Car handed back',
      body: `<p>${esc(t.customer_name)}${t.space_code ? ` · <span>Space</span> <b dir="ltr">${esc(t.space_code)}</b>` : ''}${t.key_tag ? ` · <span>Key ${esc(t.key_tag)}</span>` : ''}</p>
        ${free ? '<p class="muted">Valet parking is free of charge.</p>' : selectField('Valet fee', 'settlement', ways, ways[0][0])}`,
      onSubmit: (f) => POST(`/valet/tickets/${t.id}/return`, { settlement: free ? 'free' : f.settlement }) });
    if (!done) return;
    if (done.receipt_number) await receipt(done);
    ctx.refresh();
  });
}

function receipt(t) {
  return modal({ title: 'Receipt', submit: 'Print', cancel: 'Done', onSubmit: async () => { window.print(); return false; },
    body: `<div class="receipt" id="valet-receipt"><div class="receipt-head"><b>Valet parking</b><div class="small">${esc(t.receipt_number)} · ${fmtDateTime(t.returned_at)}</div></div>
      <dl class="kv"><dt>Car</dt><dd dir="ltr">${esc(t.plate)}</dd><dt>Guest</dt><dd>${esc(t.customer_name)}</dd>
      <dt>Valet fee</dt><dd>${money(t.subtotal)}</dd><dt>Service charge</dt><dd>${money(t.service_charge)}</dd><dt>VAT</dt><dd>${money(t.vat)}</dd>
      <dt><b>Total</b></dt><dd><b>${money(t.total)}</b></dd><dt>Paid by</dt><dd>${SETTLED[t.settlement]}</dd></dl></div>` });
}
