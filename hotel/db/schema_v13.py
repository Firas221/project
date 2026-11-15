"""Migration 13: the garage. One row per parking space, kept up to date by its sensor (or by hand)."""

MIGRATION_13 = """
CREATE TABLE parking_spaces (
    id             INTEGER PRIMARY KEY,
    code           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    level          TEXT NOT NULL DEFAULT '',
    kind           TEXT NOT NULL DEFAULT 'standard' CHECK (kind IN ('standard', 'accessible', 'electric', 'reserved')),
    -- the id the sensor or camera system uses for this space. empty: the space is marked by hand
    sensor_id      TEXT UNIQUE,
    occupied       INTEGER NOT NULL DEFAULT 0,
    occupied_since TEXT,
    -- who said so last: sensor, manual or valet
    source         TEXT NOT NULL DEFAULT '',
    last_seen_at   TEXT,
    out_of_service INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_parking_spaces_level ON parking_spaces(level, code);

-- roles that already have their permissions keep them, so give the garage to the ones that should see it
INSERT OR IGNORE INTO role_permissions (role, permission)
    SELECT r.name, p.permission FROM roles r
    JOIN (SELECT 'manager' AS role, 'parking.view' AS permission UNION ALL SELECT 'manager', 'parking.mark'
          UNION ALL SELECT 'manager', 'parking.manage' UNION ALL SELECT 'staff', 'parking.view'
          UNION ALL SELECT 'staff', 'parking.mark') p ON p.role = r.name
    WHERE EXISTS (SELECT 1 FROM role_permissions x WHERE x.role = r.name);
"""
