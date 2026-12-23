-- Step 6: Trips table (connects a route + bus + optional driver/conductor + date/time).
-- Run in MySQL Workbench -> Bus Ticket cloud (database: bus_ticket).
-- Times in departure_time are stored in UTC. trip_date is the travel date (YYYY-MM-DD).

CREATE TABLE IF NOT EXISTS trips (
    id INT AUTO_INCREMENT PRIMARY KEY,
    route_id INT NOT NULL,
    bus_id INT NOT NULL,
    driver_id INT NULL,
    conductor_id INT NULL,
    trip_date DATE NOT NULL,
    departure_time DATETIME NOT NULL,
    status ENUM('scheduled', 'running', 'completed', 'cancelled') NOT NULL DEFAULT 'scheduled',
    delay_min INT NOT NULL DEFAULT 0,
    delay_reason VARCHAR(150) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_trips_date_route (trip_date, route_id),
    FOREIGN KEY (route_id) REFERENCES routes(id),
    FOREIGN KEY (bus_id) REFERENCES buses(id),
    FOREIGN KEY (driver_id) REFERENCES users(id),
    FOREIGN KEY (conductor_id) REFERENCES users(id)
);
