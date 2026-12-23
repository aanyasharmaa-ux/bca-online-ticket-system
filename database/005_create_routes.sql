-- Step 5: Routes and ordered route_stops tables (TiDB Cloud bus_ticket).
-- Starter travel times, distances, and fares are approximate — Admin can edit them anytime.

CREATE TABLE IF NOT EXISTS routes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    route_no VARCHAR(20) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    min_fare_paise INT NOT NULL DEFAULT 1000,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS route_stops (
    route_id INT NOT NULL,
    seq INT NOT NULL,
    stop_id INT NOT NULL,
    minutes_from_origin INT NOT NULL,
    distance_km DECIMAL(6, 2) NOT NULL,
    fare_from_origin_paise INT NOT NULL,
    PRIMARY KEY (route_id, seq),
    UNIQUE KEY uq_route_stop (route_id, stop_id),
    FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE CASCADE,
    FOREIGN KEY (stop_id) REFERENCES stops(id)
);

INSERT IGNORE INTO routes (route_no, name, min_fare_paise) VALUES
    ('R1', 'ISBT Shimla - Narkanda (via Theog & Matiana)', 1000),
    ('R2', 'ISBT Shimla - Chopal (via Theog, Balsan & Deha)', 1000),
    ('R3', 'ISBT Shimla - Dhalli (City Shuttle)', 1000),
    ('R4', 'Theog - Chopal (via Gumma & Balsan)', 1000);

-- R1: ISBT Shimla -> Narkanda
INSERT IGNORE INTO route_stops (route_id, seq, stop_id, minutes_from_origin, distance_km, fare_from_origin_paise)
SELECT r.id, v.seq, s.id, v.mins, v.km, v.fare
FROM routes r
JOIN (
    SELECT 1 seq, 'ISBT Shimla' nm,     0 mins,  0.00 km,     0 fare UNION ALL
    SELECT 2,     'Victory Tunnel',    10,       3.00,     1000      UNION ALL
    SELECT 3,     'Sanjauli',          25,       7.50,     1500      UNION ALL
    SELECT 4,     'Dhalli',            35,      10.50,     2000      UNION ALL
    SELECT 5,     'Dhalli Tunnel',     42,      12.50,     2500      UNION ALL
    SELECT 6,     'Kufri',             55,      18.00,     3500      UNION ALL
    SELECT 7,     'Fagu',              70,      24.00,     4500      UNION ALL
    SELECT 8,     'Theog',             90,      32.00,     6500      UNION ALL
    SELECT 9,     'Matiana',          125,      47.00,     9500      UNION ALL
    SELECT 10,    'Narkanda',         160,      64.00,    13000
) v
JOIN stops s ON s.name = v.nm
WHERE r.route_no = 'R1';

-- R2: ISBT Shimla -> Chopal
INSERT IGNORE INTO route_stops (route_id, seq, stop_id, minutes_from_origin, distance_km, fare_from_origin_paise)
SELECT r.id, v.seq, s.id, v.mins, v.km, v.fare
FROM routes r
JOIN (
    SELECT 1 seq, 'ISBT Shimla' nm,       0 mins,  0.00 km,     0 fare UNION ALL
    SELECT 2,     'Old Bus Stand Shimla', 10,      3.20,     1000      UNION ALL
    SELECT 3,     'Chotta Shimla',        22,      6.50,     1500      UNION ALL
    SELECT 4,     'Dhalli',               40,     12.00,     2500      UNION ALL
    SELECT 5,     'Kufri',                58,     19.00,     3500      UNION ALL
    SELECT 6,     'Fagu',                 72,     25.00,     4500      UNION ALL
    SELECT 7,     'Theog',                92,     33.00,     6500      UNION ALL
    SELECT 8,     'Sainj',               118,     44.00,     8500      UNION ALL
    SELECT 9,     'Chhaila',             135,     52.00,    10000      UNION ALL
    SELECT 10,    'Deha',                155,     61.00,    12000      UNION ALL
    SELECT 11,    'Balsan',              180,     71.00,    14000      UNION ALL
    SELECT 12,    'Khirki',              205,     82.00,    16000      UNION ALL
    SELECT 13,    'Chopal',              235,     96.00,    19000
) v
JOIN stops s ON s.name = v.nm
WHERE r.route_no = 'R2';

-- R3: ISBT Shimla -> Dhalli City Shuttle
INSERT IGNORE INTO route_stops (route_id, seq, stop_id, minutes_from_origin, distance_km, fare_from_origin_paise)
SELECT r.id, v.seq, s.id, v.mins, v.km, v.fare
FROM routes r
JOIN (
    SELECT 1 seq, 'ISBT Shimla' nm,       0 mins,  0.00 km,     0 fare UNION ALL
    SELECT 2,     'Old Bus Stand Shimla', 10,      3.20,     1000      UNION ALL
    SELECT 3,     'Victory Tunnel',       15,      4.50,     1000      UNION ALL
    SELECT 4,     'Chotta Shimla',        27,      7.80,     1500      UNION ALL
    SELECT 5,     'Sanjauli',             40,     11.00,     2000      UNION ALL
    SELECT 6,     'Dhalli',               50,     13.50,     2500
) v
JOIN stops s ON s.name = v.nm
WHERE r.route_no = 'R3';

-- R4: Theog -> Chopal (via Gumma & Balsan)
INSERT IGNORE INTO route_stops (route_id, seq, stop_id, minutes_from_origin, distance_km, fare_from_origin_paise)
SELECT r.id, v.seq, s.id, v.mins, v.km, v.fare
FROM routes r
JOIN (
    SELECT 1 seq, 'Theog' nm,     0 mins,  0.00 km,     0 fare UNION ALL
    SELECT 2,     'Sainj',       25,      11.00,     2500      UNION ALL
    SELECT 3,     'Chhaila',     42,      19.00,     4000      UNION ALL
    SELECT 4,     'Gumma',       65,      29.00,     6000      UNION ALL
    SELECT 5,     'Deha',        90,      39.00,     8000      UNION ALL
    SELECT 6,     'Balsan',     115,      49.00,    10000      UNION ALL
    SELECT 7,     'Khirki',     140,      60.00,    12000      UNION ALL
    SELECT 8,     'Chopal',     170,      74.00,    15000
) v
JOIN stops s ON s.name = v.nm
WHERE r.route_no = 'R4';