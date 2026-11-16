// Browser tests: valet parking, from the car arriving to the guest asking for it back.
const test = require('node:test');
const assert = require('node:assert/strict');
const { hotel, start, stop, open, signIn, settle, sql } = require('./support');

test.before(() => start());
test.after(() => stop());

const count = async (page, id) => +(await page.locator(id).innerText());
const card = (page, plate) => page.locator('.valet-card', { hasText: plate });

test('valet: receive a car, park it (the space turns red), hand it back for cash with a receipt', async () => {
  const { context, page, problems } = await open();
  await signIn(page, 'valet');
  assert.equal(await page.locator('.brand-sub').innerText(), 'Valet');
  await page.waitForSelector('.valet-board');
  const withUs = await count(page, '#v-with-us');
  const free = await count(page, '#v-free');
  assert.equal(await card(page, 'ABC 1234').count(), 1, 'the demo car is parked');

  await page.click('#receive');
  await page.fill('.modal input[name=plate]', 'xyz 777');
  await page.fill('.modal input[name=vehicle]', 'Blue Hyundai');
  await page.fill('.modal input[name=customer_name]', 'Omar Visitor');
  await page.fill('.modal input[name=key_tag]', '31');
  await page.click('.modal button[type=submit]');
  await page.waitForSelector('[data-col=received] .valet-card:has-text("XYZ 777")');
  assert.equal(await count(page, '#v-with-us'), withUs + 1);

  await card(page, 'XYZ 777').locator('[data-park]').click();
  await page.waitForSelector('.modal select[name=space_id] option', { state: 'attached' });
  await page.selectOption('.modal select[name=space_id]', { label: 'G-04 · Ground floor' });
  await page.click('.modal button[type=submit]');
  await page.waitForSelector('[data-col=parked] .valet-card:has-text("XYZ 777")');
  assert.match(await card(page, 'XYZ 777').innerText(), /Space G-04/);
  assert.equal(await count(page, '#v-free'), free - 1);

  await page.goto(hotel.base + '/valet#/garage');
  await page.waitForSelector('.space');
  const g4 = page.locator('.space', { hasText: 'G-04' });
  assert.equal(await g4.evaluate((b) => getComputedStyle(b).backgroundColor), 'rgb(198, 40, 40)');
  assert.match(await g4.innerText(), /XYZ 777/);

  await page.goto(hotel.base + '/valet#/cashier');
  await page.waitForSelector('#open');
  await page.click('#open');
  await page.fill('.modal input[name=opening_float]', '0');
  await page.click('.modal button[type=submit]');
  await page.waitForSelector('#close');

  await page.goto(hotel.base + '/valet#/valet');
  await page.waitForSelector('.valet-board');
  await card(page, 'XYZ 777').locator('[data-back]').click();
  await page.selectOption('.modal select[name=settlement]', 'cash');
  await page.click('.modal button[type=submit]');
  await page.waitForSelector('#valet-receipt');
  const receipt = await page.locator('#valet-receipt').innerText();
  assert.match(receipt, /VLT-\d{4}-000001[\s\S]*XYZ 777[\s\S]*127\.68/);
  await page.locator('.modal button', { hasText: 'Done' }).click();
  await page.waitForFunction(() => !document.querySelector('.valet-board .valet-card[data-ticket] .valet-plate') || ![...document.querySelectorAll('.valet-board .valet-plate')].some((p) => p.textContent === 'XYZ 777'));
  assert.equal(await count(page, '#v-free'), free, 'the space is free again');
  assert.match(await page.locator('#view table').innerText(), /XYZ 777[\s\S]*Cash[\s\S]*VLT-/);
  await page.goto(hotel.base + '/valet#/cashier');
  await page.waitForSelector('#valet-cash');
  assert.match(await page.locator('#valet-cash').innerText(), /127\.68/);
  assert.deepEqual(problems, []);
  await context.close();
});

test('the guest asks for their car from their account; the valet sees it and puts the fee on the room', async () => {
  const guest = await open();
  await signIn(guest.page, 'guest');
  await guest.page.waitForSelector('.booking');
  const reservation = sql("SELECT id FROM reservations WHERE code='RHV1001'");
  await guest.page.goto(`${hotel.base}/account#/stay/${reservation}`);
  await guest.page.waitForSelector('#my-car');
  assert.match(await guest.page.locator('#my-car').innerText(), /ABC 1234[\s\S]*Bring my car/);
  await guest.page.click('#my-car [data-car]');
  await guest.page.waitForFunction(() => /On its way to the door/.test((document.querySelector('#my-car') || document.createElement('i')).textContent));
  assert.deepEqual(guest.problems, []);
  await guest.context.close();

  const { context, page, problems } = await open();
  await signIn(page, 'valet');
  await page.waitForSelector('[data-col=requested] .valet-card:has-text("ABC 1234")');
  assert.equal(await count(page, '#v-requested'), 1);
  await page.click('#bell');
  await page.waitForSelector('.bell-item');
  assert.match(await page.locator('.bell-item').first().innerText(), /Bring a car to the door[\s\S]*ABC 1234[\s\S]*G-03/);
  await page.keyboard.press('Escape');
  await page.goto(hotel.base + '/valet#/valet');
  await page.waitForSelector('.valet-board');
  await card(page, 'ABC 1234').locator('[data-back]').click();
  assert.equal(await page.locator('.modal select[name=settlement]').inputValue(), 'room');
  assert.equal(await page.locator('.modal select[name=settlement] option[value=free]').count(), 0, 'a driver cannot waive the fee');
  await page.click('.modal button[type=submit]');
  await page.waitForFunction(() => ![...document.querySelectorAll('.valet-board .valet-plate')].some((p) => p.textContent === 'ABC 1234'));
  assert.match(sql("SELECT description || ' ' || amount FROM charges WHERE category='Parking' ORDER BY id DESC LIMIT 1"), /^Valet parking VDEMO1 \(ABC 1234\) 100/);
  assert.equal(sql("SELECT occupied FROM parking_spaces WHERE code='G-03'"), '0');
  assert.deepEqual(problems, []);
  await context.close();
});

test('front desk asks for a car; the valet screen in Arabic', async () => {
  const v = await open();
  await signIn(v.page, 'valet');
  await v.page.click('#receive');
  await v.page.fill('.modal input[name=plate]', 'DSK 100');
  await v.page.fill('.modal input[name=customer_name]', 'Lobby Guest');
  await v.page.click('.modal button[type=submit]');
  await v.page.waitForSelector('.valet-card:has-text("DSK 100")');
  await v.context.close();

  const { context, page, problems } = await open();
  await signIn(page, 'frontdesk');
  await page.goto(hotel.base + '/staff#/valet');
  await page.waitForSelector('.valet-card:has-text("DSK 100")');
  assert.equal(await page.locator('#receive').count(), 0);
  assert.equal(await page.locator('[data-back]').count(), 0);
  await card(page, 'DSK 100').locator('[data-ask]').click();
  await page.waitForSelector('[data-col=requested] .valet-card:has-text("DSK 100")');
  assert.match(await card(page, 'DSK 100').innerText(), /Asked for by Sam Rivera/);
  assert.deepEqual(problems, []);
  await context.close();

  const ar = await open('ar');
  await signIn(ar.page, 'valet');
  await settle(ar.page);
  await ar.page.waitForFunction(() => (document.querySelector('#view h1') || document.createElement('i')).textContent.trim() === 'صف السيارات');
  const nav = await ar.page.$$eval('.nav a', (as) => as.map((a) => a.textContent.trim()));
  assert.ok(nav.every((l) => !/[A-Za-z]/.test(l)), `sidebar still has English: ${nav}`);
  const board = await ar.page.locator('.valet-board').innerText();
  assert.match(board, /إحضار إلى الباب[\s\S]*بانتظار الصف[\s\S]*مصفوفة/);
  assert.match(board, /طلبها Sam Rivera[\s\S]*تسليم…/);
  await ar.context.close();
});
