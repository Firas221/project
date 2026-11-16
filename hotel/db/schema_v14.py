"""Migration 14: valet parking. One ticket per car the hotel's drivers take from a guest and bring back."""

MIGRATION_14 = """
CREATE TABLE valet_tickets (
    id              INTEGER PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE,
    plate           TEXT NOT NULL,
    vehicle         TEXT NOT NULL DEFAULT '',
    customer_name   TEXT NOT NULL DEFAULT '',
    phone           TEXT NOT NULL DEFAULT '',
    reservation_id  INTEGER REFERENCES reservations(id),
    key_tag         TEXT NOT NULL DEFAULT '',
    space_id        INTEGER REFERENCES parking_spaces(id) ON DELETE SET NULL,
    status          TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received', 'parked', 'requested', 'returned')),
    notes           TEXT NOT NULL DEFAULT '',
    received_at     TEXT NOT NULL DEFAULT (datetime('now')),
    received_by     INTEGER REFERENCES users(id),
    parked_at       TEXT,
    parked_by       INTEGER REFERENCES users(id),
    requested_at    TEXT,
    requested_by    TEXT NOT NULL DEFAULT '',
    returned_at     TEXT,
    returned_by     INTEGER REFERENCES users(id),
    -- how the fee was settled: on the room bill, paid on the spot (numbered receipt), or free of charge
    settlement      TEXT NOT NULL DEFAULT '' CHECK (settlement IN ('', 'room', 'cash', 'card', 'free')),
    receipt_number  TEXT UNIQUE,
    subtotal        REAL NOT NULL DEFAULT 0,
    service_charge  REAL NOT NULL DEFAULT 0,
    vat             REAL NOT NULL DEFAULT 0,
    city_tax        REAL NOT NULL DEFAULT 0,
    total           REAL NOT NULL DEFAULT 0,
    shift_id        INTEGER REFERENCES cashier_shifts(id)
);

CREATE INDEX idx_valet_tickets_status ON valet_tickets(status);
CREATE INDEX idx_valet_tickets_reservation ON valet_tickets(reservation_id);

INSERT OR IGNORE INTO role_permissions (role, permission)
    SELECT r.name, p.permission FROM roles r
    JOIN (SELECT 'manager' AS role, 'valet.work' AS permission UNION ALL SELECT 'manager', 'valet.request'
          UNION ALL SELECT 'staff', 'valet.request') p ON p.role = r.name
    WHERE EXISTS (SELECT 1 FROM role_permissions x WHERE x.role = r.name);
"""
