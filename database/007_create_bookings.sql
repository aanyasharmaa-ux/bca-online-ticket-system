-- Step 7: Bookings and seat_legs tables (TiDB Cloud bus_ticket).
-- seat_legs prevents double-booking at the database level while allowing
-- two passengers to share the same seat on non-overlapping stops!

CREATE TABLE IF NOT EXISTS bookings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    booking_code VARCHAR(20) NOT NULL UNIQUE,
    trip_id INT NOT NULL,
    user_id INT NOT NULL,
    seat_no INT NOT NULL,
    passenger_name VARCHAR(100) NOT NULL,
    passenger_gender ENUM('female', 'male', 'other') NULL,
    from_seq INT NOT NULL,
    to_seq INT NOT NULL,
    fare_paise INT NOT NULL,
    status ENUM('confirmed', 'boarded', 'completed', 'cancelled') NOT NULL DEFAULT 'confirmed',
    request_id VARCHAR(40) NULL UNIQUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_bookings_user (user_id),
    KEY idx_bookings_trip (trip_id),
    FOREIGN KEY (trip_id) REFERENCES trips(id),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS seat_legs (
    trip_id INT NOT NULL,
    seat_no INT NOT NULL,
    leg_no INT NOT NULL,
    booking_id INT NOT NULL,
    PRIMARY KEY (trip_id, seat_no, leg_no),
    FOREIGN KEY (trip_id) REFERENCES trips(id),
    FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE CASCADE
);