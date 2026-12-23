-- Step 4: Buses table with full features + 15 starter buses (short, medium, long).
-- Run in MySQL Workbench -> Bus Ticket cloud (database: bus_ticket).

CREATE TABLE IF NOT EXISTS buses (
    id INT AUTO_INCREMENT PRIMARY KEY,
    registration_no VARCHAR(20) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    route_category ENUM('short', 'medium', 'long') NOT NULL,
    bus_type ENUM('ordinary', 'deluxe', 'volvo', 'electric') NOT NULL DEFAULT 'ordinary',
    seat_type ENUM('seater', 'semi_sleeper', 'sleeper') NOT NULL DEFAULT 'seater',
    has_ac BOOLEAN NOT NULL DEFAULT FALSE,
    has_wifi BOOLEAN NOT NULL DEFAULT FALSE,
    has_charging BOOLEAN NOT NULL DEFAULT FALSE,
    has_gps BOOLEAN NOT NULL DEFAULT TRUE,
    has_women_seats BOOLEAN NOT NULL DEFAULT TRUE,
    total_seats INT NOT NULL,
    standing_capacity INT NOT NULL DEFAULT 0,
    status ENUM('active', 'maintenance', 'retired') NOT NULL DEFAULT 'active',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT IGNORE INTO buses (
    registration_no, name, route_category, bus_type, seat_type,
    has_ac, has_wifi, has_charging, has_gps, has_women_seats,
    total_seats, standing_capacity, status
) VALUES
    -- 5 Short (Shimla local & nearby stops)
    ('HP-03-ST-0001', 'Shimla City Shuttle 1',      'short',  'electric', 'seater',       TRUE,  FALSE, TRUE,  TRUE, TRUE, 28, 12, 'active'),
    ('HP-03-ST-0002', 'Shimla City Shuttle 2',      'short',  'electric', 'seater',       TRUE,  FALSE, TRUE,  TRUE, TRUE, 28, 12, 'active'),
    ('HP-03-ST-0003', 'ISBT - Sanjauli Local',      'short',  'ordinary', 'seater',       FALSE, FALSE, FALSE, TRUE, TRUE, 32, 15, 'active'),
    ('HP-03-ST-0004', 'Old Stand - Dhalli Link',    'short',  'ordinary', 'seater',       FALSE, FALSE, FALSE, TRUE, TRUE, 32, 15, 'active'),
    ('HP-03-ST-0005', 'ISBT - Kufri Express',       'short',  'ordinary', 'seater',       FALSE, FALSE, FALSE, TRUE, TRUE, 36, 10, 'active'),

    -- 5 Medium (Theog, Matiana, Narkanda, Balsan, Deha, Chopal)
    ('HP-03-ST-0006', 'Shimla - Theog Ordinary',    'medium', 'ordinary', 'seater',       FALSE, FALSE, FALSE, TRUE, TRUE, 40, 10, 'active'),
    ('HP-03-ST-0007', 'Shimla - Narkanda Express',  'medium', 'deluxe',   'semi_sleeper', TRUE,  FALSE, TRUE,  TRUE, TRUE, 36,  0, 'active'),
    ('HP-03-ST-0008', 'Shimla - Matiana Hill Line', 'medium', 'ordinary', 'seater',       FALSE, FALSE, FALSE, TRUE, TRUE, 40,  8, 'active'),
    ('HP-03-ST-0009', 'Shimla - Balsan Valley',     'medium', 'deluxe',   'seater',       FALSE, FALSE, TRUE,  TRUE, TRUE, 36,  5, 'active'),
    ('HP-03-ST-0010', 'Shimla - Chopal Connect',    'medium', 'electric', 'semi_sleeper', TRUE,  TRUE,  TRUE,  TRUE, TRUE, 34,  0, 'active'),

    -- 5 Long (long-distance hill & interstate)
    ('HP-03-ST-0011', 'Shimla - Rampur Deluxe',     'long',   'deluxe',   'semi_sleeper', TRUE,  FALSE, TRUE,  TRUE, TRUE, 38,  0, 'active'),
    ('HP-03-ST-0012', 'Shimla - Nerwa Express',     'long',   'ordinary', 'seater',       FALSE, FALSE, TRUE,  TRUE, TRUE, 42,  0, 'active'),
    ('HP-03-ST-0013', 'Shimla - Chandigarh AC',     'long',   'volvo',    'semi_sleeper', TRUE,  TRUE,  TRUE,  TRUE, TRUE, 40,  0, 'active'),
    ('HP-03-ST-0014', 'Shimla - Delhi Volvo',       'long',   'volvo',    'sleeper',      TRUE,  TRUE,  TRUE,  TRUE, TRUE, 32,  0, 'active'),
    ('HP-03-ST-0015', 'Shimla - Manali Cruiser',    'long',   'deluxe',   'semi_sleeper', TRUE,  TRUE,  TRUE,  TRUE, TRUE, 36,  0, 'maintenance');