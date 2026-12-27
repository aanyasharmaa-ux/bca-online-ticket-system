-- Step 14: Live bus GPS tracking and road traffic status (TiDB Cloud bus_ticket).
-- Updated by Driver, Conductor, or Admin; viewed live on Admin, Passenger, and Home maps.

CREATE TABLE IF NOT EXISTS trip_locations (
    trip_id INT PRIMARY KEY,
    lat DECIMAL(9, 6) NOT NULL,
    lng DECIMAL(9, 6) NOT NULL,
    speed_kmh INT NOT NULL DEFAULT 32,
    traffic_status ENUM('clear', 'moderate', 'heavy') NOT NULL DEFAULT 'clear',
    traffic_note VARCHAR(150) NULL,
    current_stop_seq INT NOT NULL DEFAULT 1,
    updated_by INT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
    FOREIGN KEY (updated_by) REFERENCES users(id)
);
