-- Step 2: Create the users table for dynamic registration and login.
-- Runs on whichever database your connection / .env selects (e.g., bus_ticket on TiDB Cloud).

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('passenger', 'student', 'driver', 'conductor', 'admin') NOT NULL DEFAULT 'passenger',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
