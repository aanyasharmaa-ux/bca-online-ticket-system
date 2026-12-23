-- Step 3: Bus stops table + initial Shimla / Narkanda / Balsan / Chopal stops.
-- Run in MySQL Workbench -> Bus Ticket cloud (database: bus_ticket).
-- Note: GPS coordinates are approximate town-center points; update exact bus-stand pins anytime.

CREATE TABLE IF NOT EXISTS stops (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    name_hi VARCHAR(100) NULL,
    landmark VARCHAR(150) NULL,
    lat DECIMAL(9, 6) NOT NULL,
    lng DECIMAL(9, 6) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT IGNORE INTO stops (name, landmark, lat, lng) VALUES
    -- Shimla local corridor
    ('ISBT Shimla', 'Tutikandi', 31.109000, 77.149300),
    ('Old Bus Stand Shimla', 'Main City Stand', 31.103750, 77.168630),
    ('Victory Tunnel', 'Central Shimla', 31.104800, 77.162700),
    ('Chotta Shimla', 'Shimla', 31.096000, 77.179000),
    ('Sanjauli', 'Sanjauli Chowk', 31.115500, 77.204500),
    ('Dhalli', 'Dhalli Junction', 31.105800, 77.214800),
    ('Dhalli Tunnel', 'Bypass', 31.100200, 77.226500),

    -- NH-5 corridor (Theog -> Matiana -> Narkanda)
    ('Kufri', 'NH-5', 31.097900, 77.267800),
    ('Fagu', 'NH-5', 31.085700, 77.300900),
    ('Theog', 'Theog Bus Stand', 31.121600, 77.358400),
    ('Matiana', 'NH-5', 31.210200, 77.405600),
    ('Narkanda', 'Narkanda Bus Stand', 31.266700, 77.450000),

    -- Theog -> Balsan / Deha -> Chopal corridor
    ('Sainj', 'Sainj Junction', 31.042240, 77.372730),
    ('Chhaila', 'Balsan Valley', 31.097400, 77.425100),
    ('Deha', 'Deha Market', 31.043820, 77.454890),
    ('Gumma', 'Upper Shimla', 31.125060, 77.487190),
    ('Balsan', 'Darbar Balsan', 31.040990, 77.516350),
    ('Khirki', 'Khirki Ghati', 31.003500, 77.525800),
    ('Chopal', 'Chopal Bus Stand', 30.949120, 77.591070);

    