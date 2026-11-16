// Entry point for the staff portals. The page's <body data-portal="..."> selects which one starts.
import { startPortal } from '../core/shell.js';
import { DETAIL_ROUTES, SCREENS, newReservation } from './catalog.js';
import { housekeepingBoardView, myHistoryView, myTasksView } from '../views/operations.js';
import { deliveredView } from '../views/kitchen.js';

const has = (u, p) => u.role === 'admin' || u.permissions.includes(p);
const booking = { label: '+ New reservation', perm: 'reservations.manage', run: () => newReservation() };

const PORTALS = {
  // Administrator: the whole hotel, plus users, roles, settings and the audit log.
  admin: {
    title: 'Administration', allow: (u) => u.role === 'admin', topAction: booking,
    keys: ['dashboard', 'calendar', 'reservations', 'waitlist', 'events', 'guests', 'cashier', 'companies', 'invoices', '|',
      'housekeeping', 'maintenance', 'requests', 'orders', 'restaurant', 'tickets', 'menu', 'garage', 'valet', 'lost-found', 'reviews', '|',
      'rooms', 'inventory', 'reports', 'night-audit', 'roster', '|', 'users', 'roles', 'settings', 'audit'],
  },
  // Manager: every department, rates, reports, the audit log and closing the day — but not users, roles or settings.
  manager: {
    title: 'Management', allow: (u) => u.role === 'admin' || u.role === 'manager', topAction: booking,
    keys: ['dashboard', 'calendar', 'reservations', 'waitlist', 'events', 'guests', 'cashier', 'companies', 'invoices', '|',
      'housekeeping', 'maintenance', 'requests', 'orders', 'restaurant', 'tickets', 'menu', 'garage', 'valet', 'lost-found', 'reviews', '|',
      'rooms', 'inventory', 'reports', 'night-audit', 'roster', 'audit'],
  },
  // Accountant: reports, tax invoices, corporate accounts and cashier shifts; reservations and guests are read-only.
  finance: {
    title: 'Accounting', allow: (u) => has(u, 'billing.view') && has(u, 'reports.view'),
    keys: ['reports', 'invoices', 'companies', 'cashier', 'night-audit', '|', 'reservations', 'events', 'guests', 'inventory'],
    screens: { inventory: { label: 'Stock value' } },
  },
  // Maintenance technician: repair tickets, room list, found items and supplies.
  maintenance: {
    title: 'Maintenance', allow: (u) => has(u, 'maintenance.manage'),
    keys: ['maintenance', 'rooms', 'lost-found', 'supplies'],
    screens: { maintenance: { label: 'Repair tickets' }, rooms: { label: 'Rooms' } },
  },
  // Waiter: the restaurant floor, checks and receipts.
  restaurant: {
    title: 'Restaurant', allow: (u) => has(u, 'restaurant.serve'),
    keys: ['restaurant', 'tickets', 'cashier', 'maintenance'],
    screens: { restaurant: { label: 'Tables' }, cashier: { label: 'My till', perm: 'restaurant.serve' }, tickets: { label: 'Kitchen queue', perm: 'restaurant.serve' }, maintenance: { label: 'Report an issue' } },
  },
  // Valet driver: the cars being looked after, the garage map and the till.
  valet: {
    title: 'Valet', allow: (u) => has(u, 'valet.work'),
    keys: ['valet', 'garage', 'cashier', 'maintenance'],
    screens: { valet: { label: 'Cars' }, cashier: { label: 'My till', perm: 'valet.work' }, maintenance: { label: 'Report an issue' } },
  },
  // Storekeeper: stock, purchasing and the departments' supply requests.
  store: {
    title: 'Store', allow: (u) => has(u, 'inventory.manage'),
    keys: ['inventory', 'maintenance'],
    screens: { inventory: { label: 'Stock & purchasing' }, maintenance: { label: 'Report an issue' } },
  },
  // Front desk: reservations, guests, billing and guest services.
  staff: {
    title: 'Front desk', allow: (u) => has(u, 'dashboard.view'), topAction: booking,
    keys: ['dashboard', 'calendar', 'reservations', 'waitlist', 'events', 'guests', 'cashier', 'companies', 'invoices', '|',
      'housekeeping', 'maintenance', 'requests', 'orders', 'garage', 'valet', 'lost-found', 'reviews', '|', 'rooms', 'inventory', 'supplies', 'reports'],
  },
  // Chef: kitchen order board, menu & recipes, kitchen stock and supply requests.
  kitchen: {
    title: 'Kitchen', allow: (u) => has(u, 'kitchen.view'),
    keys: ['orders', 'tickets', 'history', 'menu', 'supplies', 'inventory', 'maintenance'],
    screens: {
      orders: { label: 'Order board' },
      history: { label: 'Order history', icon: 'list', perm: 'kitchen.view', view: deliveredView },
      inventory: { label: 'Stock levels' },
      maintenance: { label: 'Report an issue' },
    },
  },
  // Housekeeper (maid): my rooms, completed work, lost & found, supplies, report issues.
  housekeeping: {
    title: 'Housekeeping', allow: (u) => has(u, 'housekeeping.work') || has(u, 'housekeeping.manage'),
    keys: ['tasks', 'history', 'rooms', 'lost-found', 'supplies', 'maintenance'],
    screens: {
      rooms: { label: 'Rooms' },   // supervisors only: housekeepers do not have "rooms.view"
      // Housekeepers see their own rooms; supervisors without "work" permission get the full board.
      tasks: { label: 'My rooms', icon: 'housekeeping', perm: null, live: 30,
        view: (el, a) => (a.ctx.can('housekeeping.work') ? myTasksView : housekeepingBoardView)(el, a) },
      history: { label: 'Completed work', icon: 'list', perm: 'housekeeping.work', view: myHistoryView },
      maintenance: { label: 'Report an issue' },
    },
  },
};

const key = document.body.dataset.portal;
const def = PORTALS[key];
if (def) {
  const screen = (k) => ({ ...(SCREENS[k] || {}), ...((def.screens || {})[k] || {}) });
  // every member of staff gets "My shifts" (their planned shifts and their clock) at the end of their menu
  const nav = def.keys.concat(['|', 'my-shifts']).map((k, i) => (k === '|' ? { sep: true } : { ...screen(k), path: i === 0 ? '' : k }));
  if (key === 'housekeeping') nav[0].labelFor = (u) => (has(u, 'housekeeping.work') ? 'My rooms' : 'Housekeeping board');
  const home = def.keys[0];
  startPortal({
    key, title: def.title, allow: def.allow, topAction: def.topAction, nav,
    // the home screen is also reachable by its own name (e.g. #/dashboard)
    routes: [{ pattern: new RegExp(`^${home}$`), nav: '', perm: screen(home).perm, view: screen(home).view, live: screen(home).live }].concat(DETAIL_ROUTES),
  });
}
