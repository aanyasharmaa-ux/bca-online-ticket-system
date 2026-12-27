-- Step 13: Saved Daily, Weekly, and Monthly Admin Reports (TiDB Cloud bus_ticket).

CREATE TABLE IF NOT EXISTS saved_reports (
    id INT AUTO_INCREMENT PRIMARY KEY,
    report_type ENUM('daily', 'weekly', 'monthly') NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    total_trips INT NOT NULL DEFAULT 0,
    total_bookings INT NOT NULL DEFAULT 0,
    cancelled_bookings INT NOT NULL DEFAULT 0,
    total_revenue_paise BIGINT NOT NULL DEFAULT 0,
    passes_issued INT NOT NULL DEFAULT 0,
    generated_by INT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_reports_type_period (report_type, period_start),
    FOREIGN KEY (generated_by) REFERENCES users(id)
);