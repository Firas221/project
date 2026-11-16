// Browser tests: the garage map (red = car, green = free) and its counts.
const test = require('node:test');
const assert = require('node:assert/strict');
const { hotel, start, stop, open, signIn, settle } = require('./support');

test.before(() => start());
test.after(() => stop());

const count = async (page, id) => +(await page.locator(id).innerText());
const colour = (page, code) => page.locator('.space', { hasText: code }).evaluate((b) => getComputedStyle(b).backgroundColor);
const RED = 'rgb(198, 40, 40)';
const GREEN = 'rgb(31, 157, 85)';
let key = '';

const sensor = (readings) => fetch(hotel.base + '/api/parking/sensor', {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Sensor-Key': key }, body: JSON.stringify({ readings }),
}).then((r) => r.json());

test('manager: add spaces and create the sensor key', async () => {
  const { context, page, problems } = await open();
  await signIn(page, 'manager');
  await page.goto(hotel.base + '/manager#/garage');
  await page.waitForSelector('.space');
  assert.equal(await count(page, '#p-total'), 30);
  await page.click('#setup');
  await page.waitForSelector('#spaces-list tr[data-row]');
  await page.fill('.modal input[name=prefix]', 'R-');
  await page.fill('.modal input[name=count]', '4');
  await page.fill('.modal input[name=level]', 'Roof');
  await page.fill('.modal input[name=sensor_prefix]', 'roof-');
  await page.click('#add-spaces');
  await page.waitForSelector('#spaces-list tr:has-text("R-04")');
  assert.equal(await page.locator('#spaces-list tr:has-text("R-04") input[data-sensor]').inputValue(), 'roof-04');
  await page.click('#new-key');
  await page.waitForFunction(() => /^pk_/.test((document.querySelector('#sensor-key') || document.createElement('i')).textContent));
  key = await page.locator('#sensor-key').innerText();
  await page.locator('#spaces-list tr:has-text("R-04") input[data-oos]').check();
  await page.waitForFunction(() => { const b = document.querySelector('#spaces-list tr:nth-last-child(1) input[data-oos]'); return b && b.checked; });
  await page.locator('.modal button', { hasText: 'Done' }).click();
  await page.waitForSelector('.garage-level:has-text("Roof")');
  assert.equal(await count(page, '#p-total'), 33, 'three of the four new spaces count, one is out of service');
  assert.equal(await colour(page, 'R-01'), GREEN);
  assert.equal(await page.locator('.space.closed').count(), 1);
  assert.deepEqual(problems, []);
  await context.close();
});

test('front desk: a sensor report turns the space red by itself, and the counts follow', async () => {
  const { context, page, problems } = await open();
  await signIn(page, 'frontdesk');
  await page.goto(hotel.base + '/staff#/garage');
  await page.waitForSelector('.space');
  const used = await count(page, '#p-used');
  const free = await count(page, '#p-free');
  assert.equal(used, 11);
  assert.equal(used + free, await count(page, '#p-total'));
  assert.equal(await page.locator('.space.used').count(), used);
  assert.equal(await page.locator('.space.free').count(), free);
  assert.equal(await colour(page, 'B1-01'), RED);
  assert.equal(await colour(page, 'B1-02'), GREEN);
  assert.equal(await page.locator('#setup').count(), 0, 'the front desk does not set the garage up');

  // a car drives into B1-02 and the one in B1-01 leaves: nobody touches the screen
  const out = await sensor([{ sensor_id: 'sensor-b1-02', occupied: true }, { sensor_id: 'sensor-b1-03', occupied: true }, { sensor_id: 'sensor-b1-01', occupied: false }]);
  assert.equal(out.changed, 3);
  await page.waitForFunction(() => (document.querySelector('#p-used') || document.createElement('i')).textContent === '12', null, { timeout: 15000 });
  assert.equal(await colour(page, 'B1-02'), RED);
  assert.equal(await colour(page, 'B1-03'), RED);
  assert.equal(await colour(page, 'B1-01'), GREEN);
  assert.equal(await count(page, '#p-free'), free - 1);
  assert.match(await page.locator('.level-count[data-level="Basement 1"]').innerText(), /8 used · 10 free/);

  // a space without a sensor is changed by hand
  await page.locator('.space', { hasText: 'G-01' }).click();
  await page.waitForFunction(() => (document.querySelector('#p-used') || document.createElement('i')).textContent === '13');
  assert.equal(await colour(page, 'G-01'), RED);
  await page.locator('.space', { hasText: 'G-01' }).click();
  await page.waitForFunction(() => (document.querySelector('#p-used') || document.createElement('i')).textContent === '12');
  assert.equal(await colour(page, 'G-01'), GREEN);
  assert.deepEqual(problems, []);
  await context.close();
});

test('the garage in Arabic, and who may see it', async () => {
  const { context, page } = await open('ar');
  await signIn(page, 'frontdesk');
  await page.goto(hotel.base + '/staff#/garage');
  await settle(page);
  await page.waitForFunction(() => (document.querySelector('#view h1') || document.createElement('i')).textContent.trim() === 'الجراج');
  const tiles = await page.locator('#garage-totals').innerText();
  assert.match(tiles, /أماكن الانتظار[\s\S]*مشغولة[\s\S]*(متاحة|فارغة)/);
  assert.ok(!/[A-Za-z]{3,}/.test(tiles), `tiles still have English: ${tiles}`);
  assert.match(await page.locator('.space.free').first().innerText(), /متاح|فارغة/);
  await context.close();

  const waiter = await open();
  await signIn(waiter.page, 'waiter');
  assert.equal(await waiter.page.locator('.nav a[href="#/garage"]').count(), 0);
  await waiter.context.close();
});
