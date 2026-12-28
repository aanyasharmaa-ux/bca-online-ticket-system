-- Step 15: Passenger contact, UPI QR / Cash-on-Bus payment details, and Admin payment settings (TiDB Cloud bus_ticket).

ALTER TABLE bookings ADD COLUMN IF NOT EXISTS passenger_mobile VARCHAR(20) NULL;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS passenger_email VARCHAR(150) NULL;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS passenger_age INT NULL;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS boarding_note VARCHAR(160) NULL;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payment_method ENUM('upi_qr', 'cash_on_bus') NOT NULL DEFAULT 'upi_qr';
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payment_status ENUM('paid', 'pending_verification', 'pay_on_bus', 'refunded') NOT NULL DEFAULT 'pending_verification';
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payment_reference VARCHAR(80) NULL;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS paid_at DATETIME NULL;

CREATE TABLE IF NOT EXISTS payment_settings (
    id INT PRIMARY KEY,
    payee_name VARCHAR(120) NOT NULL DEFAULT 'TransitOS Smart Bus',
    upi_id VARCHAR(120) NULL,
    allow_cod BOOLEAN NOT NULL DEFAULT TRUE,
    payment_note VARCHAR(255) NULL,
    qr_image_data MEDIUMTEXT NULL,
    updated_by INT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (updated_by) REFERENCES users(id)
);

INSERT IGNORE INTO payment_settings (id, payee_name, allow_cod, payment_note)
VALUES (
    1,
    'TransitOS Smart Bus',
    TRUE,
    'Scan the UPI QR code to pay your ticket fare, then enter the 12-digit UTR / Transaction ID below.'
);
